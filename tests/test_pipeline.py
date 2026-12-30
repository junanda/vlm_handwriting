import dataclasses
import json
import math
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app.adapters.schema_registry import get_profile
from app.adapters.vlm import VLMClient
from app.config import get_settings
from app.domain.confidence import word_confidences
from app.domain.reading import CallResult
from app.entrypoints import worker
from app.services import pipeline

from .conftest import jpeg_bytes

LOGBOOK = {
    "document_type": "logbook_harian_teknisi",
    "page_number_detected": 4,
    "header_context": {"tanggal": "2026-12-20", "lokasi_atau_unit": "Gardu Induk", "petugas_piket": "Budi"},
    "extracted_records": [{"jam": "08:30", "aktivitas_atau_temuan": "Cek trafo", "status": "Normal",
                           "tindak_lanjut": None, "paraf": True, "field_flags": []}],
}
OCR_TEXT = "Tanggal 20/12/2026 Gardu Induk Petugas Budi 08:30 Cek trafo Normal"


def ok(data=None, content="", tokens=None):
    return CallResult(content, data, "stop", 1.0, 10, 10, tokens or [])


def tokens_for(text: str, low: dict[str, float] | None = None):
    """One token per word (plus the space), with the given probabilities for some words."""
    out = []
    for i, w in enumerate(text.split(" ")):
        out.append(((" " if i else "") + w, math.log((low or {}).get(w, 0.999))))
    return out


class FakeClient:
    calls: list = []
    script: dict = {}

    def __init__(self, s):
        self.base_url = s.vlm_base_url

    def _take(self, name, *args):
        FakeClient.calls.append((name, self.base_url, args))
        r = FakeClient.script[name]
        return r.pop(0) if isinstance(r, list) else r

    def ocr_text(self, image_path, model, max_side=None, prompt=""):
        return self._take("ocr", model, max_side, prompt)

    def map_text(self, text, profile, model):
        return self._take("map", text, model)

    def extract_vlm(self, image_path, profile, model=None, max_side=None):
        return self._take("vlm", max_side)


@pytest.fixture
def fake(tmp_path):
    FakeClient.calls, FakeClient.script = [], {}
    img = tmp_path / "p.jpg"
    img.write_bytes(jpeg_bytes())
    s = dataclasses.replace(get_settings(), pipeline_mode="pola2", ocr_base_url="http://ocr:9000/v1",
                            vlm_base_url="http://vlm:8000/v1", ocr_model="glm-ocr", vlm_model="qwen")
    return s, str(img)


def test_pola2_reads_then_maps(fake):
    s, img = fake
    FakeClient.script = {"ocr": ok(content=OCR_TEXT, tokens=tokens_for(OCR_TEXT)), "map": ok(LOGBOOK)}
    env = pipeline.process_page(img, get_profile("logbook_operasional"), s, make_reader=FakeClient)
    assert [(c[0], c[1]) for c in FakeClient.calls] == [("ocr", "http://ocr:9000/v1"), ("map", "http://vlm:8000/v1")]
    assert FakeClient.calls[0][2] == ("glm-ocr", 1280, "Text Recognition:")
    assert FakeClient.calls[1][2] == (OCR_TEXT, "qwen")
    assert env["pipeline"] == "pola2" and env["model"] == "glm-ocr + qwen" and env["ocr_text"] == OCR_TEXT
    assert env["document_metadata"]["review_gate"] == "green"
    assert env["quality"]["latency_s"] == 2.0
    assert env["quality"]["ocr_confidence"] == 0.999 and env["quality"]["ocr_doubts"] == 0


def test_low_confidence_ocr_word_marks_its_field(fake):
    s, img = fake
    toks = tokens_for(OCR_TEXT, {"trafo": 0.42})
    FakeClient.script = {"ocr": ok(content=OCR_TEXT, tokens=toks), "map": ok(LOGBOOK)}
    env = pipeline.process_page(img, get_profile("logbook_operasional"), s, make_reader=FakeClient)
    meta = env["document_metadata"]
    assert meta["review_gate"] == "yellow"
    assert meta["review_reasons"] == ["extracted_records[0].aktivitas_atau_temuan: OCR ragu membaca 'trafo' (0.42)"]
    assert env["quality"]["ocr_doubts"] == 1 and 0.9 < env["quality"]["ocr_confidence"] < 0.999


def test_health_profile_compares_with_a_direct_reading(fake):
    s, img = fake
    health = {
        "document_type": "catatan_pemeriksaan_berkala", "page_number_detected": 1,
        "header_context": {"nama_subjek": "Siti", "nomor_registrasi": "REG-2026-0001"},
        "extracted_records": [{"tanggal_periksa": "2026-12-06", "keluhan": "Batuk", "tekanan_darah": "120/80",
                               "berat_badan_kg": 58, "tindakan_dan_terapi": "Paracetamol 3x1",
                               "pemeriksa": "dr. Hasan", "field_flags": []}],
    }
    direct = {**health, "extracted_records": [dict(health["extracted_records"][0], tekanan_darah="126/80")]}
    text = "Siti REG-2026-0001 6/12/2026 Batuk 120/80 58 Paracetamol 3x1 dr. Hasan"
    FakeClient.script = {"ocr": ok(content=text, tokens=tokens_for(text)), "map": ok(health), "vlm": ok(direct)}
    env = pipeline.process_page(img, get_profile("catatan_kesehatan"), s, make_reader=FakeClient)
    assert [c[0] for c in FakeClient.calls] == ["ocr", "map", "vlm"]
    assert env["document_metadata"]["review_reasons"] == [
        "extracted_records[0].tekanan_darah: OCR dan pembacaan langsung berbeda"]


def test_ocr_failure_falls_back_to_pola1(fake):
    s, img = fake
    looped = ok(content="ab " * 50)
    looped.error = "output berulang (repetition loop): halaman perlu dicek manual atau difoto ulang"
    FakeClient.script = {"ocr": looped, "vlm": ok(LOGBOOK)}
    env = pipeline.process_page(img, get_profile("logbook_operasional"), s, make_reader=FakeClient)
    assert [c[0] for c in FakeClient.calls] == ["ocr", "vlm"]
    assert env["pipeline"] == "pola1" and env["model"] == "qwen" and "ocr_confidence" not in env["quality"]
    assert any("dibaca dengan Pola 1" in w for w in env["quality"]["warnings"])
    assert env["document_metadata"]["review_gate"] == "green"


def test_ocr_server_down_is_retried_not_rerouted(fake):
    s, img = fake
    down = CallResult("", None, None, 0.1, None, None, error="APIConnectionError: refused", transient=True)
    FakeClient.script = {"ocr": down}
    env = pipeline.process_page(img, get_profile("logbook_operasional"), s, make_reader=FakeClient)
    assert [c[0] for c in FakeClient.calls] == ["ocr"]
    assert env["quality"]["retryable"] is True


def test_profile_chooses_its_pipeline(fake):
    s, img = fake
    FakeClient.script = {"vlm": ok(LOGBOOK)}
    env = pipeline.process_page(img, get_profile("logbook_operasional") | {"pipeline": "pola1"}, s, make_reader=FakeClient)
    assert env["pipeline"] == "pola1" and [c[0] for c in FakeClient.calls] == ["vlm"]


def test_unknown_mode_is_an_error(fake):
    s, img = fake
    with pytest.raises(ValueError):
        pipeline.process_page(img, get_profile("logbook_operasional"), dataclasses.replace(s, pipeline_mode="pola3"),
                              make_reader=FakeClient)


def test_word_confidence_takes_the_weakest_token():
    words = word_confidences("Batuk pilek", [("Bat", math.log(0.99)), ("uk", math.log(0.4)), (" pilek", math.log(0.98))])
    assert [(w, round(p, 2)) for w, p in words] == [("batuk", 0.4), ("pilek", 0.98)]


def test_single_letters_are_not_flagged():
    issues = pipeline.doubtful_words({"a": "x y Budi"}, [("x", 0.1), ("budi", 0.5)], 0.7)
    assert [i.message for i in issues] == ["OCR ragu membaca 'budi' (0.50)"]


def test_short_numbers_only_match_whole_values():
    data = {"page_number_detected": 12, "tanggal": "2026-12-06", "isi": "Rapat 12 orang"}
    issues = pipeline.doubtful_words(data, [("12", 0.6)], 0.7)
    assert [i.path for i in issues] == ["page_number_detected"]


def test_pola1_health_page_is_read_twice_at_two_sizes(fake):
    s, img = fake
    s = dataclasses.replace(s, pipeline_mode="pola1", img_max_side=1000)
    second = {**LOGBOOK, "extracted_records": [dict(LOGBOOK["extracted_records"][0], jam="08:50")]}
    FakeClient.script = {"vlm": [ok(LOGBOOK), ok(second)]}
    profile = get_profile("logbook_operasional") | {"self_consistency": True}
    env = pipeline.pola1(img, profile, s, FakeClient)
    assert [c[2] for c in FakeClient.calls] == [(None,), (800,)]
    assert env["document_metadata"]["review_reasons"] == [
        "extracted_records[0].jam: hasil dua kali pembacaan berbeda"]


def test_worker_reads_pages_with_the_vlm_client():
    assert worker.read_page.func is pipeline.process_page
    assert worker.read_page.keywords == {"make_reader": VLMClient}


def test_vlm_client_speaks_the_openai_api(tmp_path):
    """The real client against a local HTTP server: what is sent, and how the reply is read."""
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            seen.append((self.path, json.loads(self.rfile.read(int(self.headers["content-length"])))))
            text = json.dumps(LOGBOOK)
            body = json.dumps({
                "id": "1", "object": "chat.completion", "created": 0, "model": "qwen",
                "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": text},
                             "logprobs": {"content": [{"token": text, "logprob": -0.01, "bytes": None, "top_logprobs": []}]}}],
                "usage": {"prompt_tokens": 5, "completion_tokens": 7, "total_tokens": 12}}).encode()
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        img = tmp_path / "p.jpg"
        img.write_bytes(jpeg_bytes())
        s = dataclasses.replace(get_settings(), pipeline_mode="pola1", vlm_model="qwen", vlm_json_schema=True,
                                vlm_logprobs=True, vlm_base_url=f"http://127.0.0.1:{server.server_port}/v1")
        env = worker.read_page(str(img), get_profile("logbook_operasional"), s)
    finally:
        server.shutdown()
        server.server_close()
    path, sent = seen[0]
    assert len(seen) == 1 and path == "/v1/chat/completions" and sent["model"] == "qwen"
    assert sent["response_format"]["type"] == "json_schema" and sent["logprobs"] is True
    assert sent["messages"][1]["content"][0]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert env["document_metadata"]["review_gate"] == "green" and env["quality"]["completion_tokens"] == 7
    assert env["extracted_records"][0]["aktivitas_atau_temuan"] == "Cek trafo"


def test_a_cut_answer_fills_the_form_but_stays_red(fake):
    s, img = fake
    FakeClient.script = {"vlm": dataclasses.replace(ok(LOGBOOK), finish_reason="length", error="output berulang")}
    env = pipeline.process_page(img, get_profile("logbook_operasional") | {"pipeline": "pola1"}, s, make_reader=FakeClient)
    assert env["header_context"]["petugas_piket"] == "Budi" and env["document_metadata"]["review_gate"] == "red"


def test_a_missed_table_is_not_green(fake):
    s, img = fake
    FakeClient.script = {"vlm": ok(LOGBOOK | {"extracted_records": []})}
    env = pipeline.process_page(img, get_profile("logbook_operasional") | {"pipeline": "pola1"}, s, make_reader=FakeClient)
    assert env["document_metadata"]["review_gate"] == "yellow"
    assert env["document_metadata"]["review_reasons"] == ["extracted_records: tidak ada baris tabel yang terbaca"]
