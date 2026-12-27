import dataclasses
import math

import pytest

from app import pipeline
from app.config import get_settings
from app.confidence import word_confidences
from app.extractor import CallResult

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
def fake(monkeypatch, tmp_path):
    FakeClient.calls, FakeClient.script = [], {}
    monkeypatch.setattr(pipeline, "VLMClient", FakeClient)
    img = tmp_path / "p.jpg"
    img.write_bytes(jpeg_bytes())
    s = dataclasses.replace(get_settings(), pipeline_mode="pola2", ocr_base_url="http://ocr:9000/v1",
                            vlm_base_url="http://vlm:8000/v1", ocr_model="glm-ocr", vlm_model="qwen")
    return s, str(img)


def test_pola2_reads_then_maps(fake):
    s, img = fake
    FakeClient.script = {"ocr": ok(content=OCR_TEXT, tokens=tokens_for(OCR_TEXT)), "map": ok(LOGBOOK)}
    env = pipeline.process_page(img, "logbook_operasional", s)
    assert [(c[0], c[1]) for c in FakeClient.calls] == [("ocr", "http://ocr:9000/v1"), ("map", "http://vlm:8000/v1")]
    assert FakeClient.calls[0][2] == ("glm-ocr", 1280, "Text Recognition:")
    assert FakeClient.calls[1][2] == (OCR_TEXT, "qwen")
    assert env["pipeline"] == "pola2" and env["model"] == "glm-ocr + qwen" and env["ocr_text"] == OCR_TEXT
    assert env["document_metadata"]["review_gate"] == "green"
    assert env["quality"]["latency_s"] == 2.0


def test_low_confidence_ocr_word_marks_its_field(fake):
    s, img = fake
    toks = tokens_for(OCR_TEXT, {"trafo": 0.42})
    FakeClient.script = {"ocr": ok(content=OCR_TEXT, tokens=toks), "map": ok(LOGBOOK)}
    env = pipeline.process_page(img, "logbook_operasional", s)
    meta = env["document_metadata"]
    assert meta["review_gate"] == "yellow"
    assert meta["review_reasons"] == ["extracted_records[0].aktivitas_atau_temuan: OCR ragu membaca 'trafo' (0.42)"]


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
    env = pipeline.process_page(img, "catatan_kesehatan", s)
    assert [c[0] for c in FakeClient.calls] == ["ocr", "map", "vlm"]
    assert env["document_metadata"]["review_reasons"] == [
        "extracted_records[0].tekanan_darah: OCR dan pembacaan langsung berbeda"]


def test_ocr_failure_falls_back_to_pola1(fake):
    s, img = fake
    looped = ok(content="ab " * 50)
    looped.error = "output berulang (repetition loop): halaman perlu dicek manual atau difoto ulang"
    FakeClient.script = {"ocr": looped, "vlm": ok(LOGBOOK)}
    env = pipeline.process_page(img, "logbook_operasional", s)
    assert [c[0] for c in FakeClient.calls] == ["ocr", "vlm"]
    assert env["pipeline"] == "pola1" and env["model"] == "qwen"
    assert any("dibaca dengan Pola 1" in w for w in env["quality"]["warnings"])
    assert env["document_metadata"]["review_gate"] == "green"


def test_ocr_server_down_is_retried_not_rerouted(fake):
    s, img = fake
    down = CallResult("", None, None, 0.1, None, None, error="APIConnectionError: refused", transient=True)
    FakeClient.script = {"ocr": down}
    env = pipeline.process_page(img, "logbook_operasional", s)
    assert [c[0] for c in FakeClient.calls] == ["ocr"]
    assert env["quality"]["retryable"] is True


def test_profile_chooses_its_pipeline(fake, monkeypatch):
    s, img = fake
    real = pipeline.get_profile
    monkeypatch.setattr(pipeline, "get_profile", lambda n: real(n) | {"pipeline": "pola1"})
    FakeClient.script = {"vlm": ok(LOGBOOK)}
    env = pipeline.process_page(img, "logbook_operasional", s)
    assert env["pipeline"] == "pola1" and [c[0] for c in FakeClient.calls] == ["vlm"]


def test_unknown_mode_is_an_error(fake):
    s, img = fake
    with pytest.raises(ValueError):
        pipeline.process_page(img, "logbook_operasional", dataclasses.replace(s, pipeline_mode="pola3"))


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
