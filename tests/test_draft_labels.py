import json
import sys

import pytest

from app.adapters.schema_registry import load_profiles
from app.config import ROOT
from app.domain.reading import CallResult

from .conftest import jpeg_bytes

sys.path.insert(0, str(ROOT / "scripts"))
import bench  # noqa: E402
import draft_labels as dl  # noqa: E402

PROFILES = load_profiles()


def page(**row):
    return {"document_type": "logbook_harian_teknisi", "page_number_detected": 4,
            "header_context": {"tanggal": "20/12/2026", "lokasi_atau_unit": "Gardu", "petugas_piket": "Budi"},
            "extracted_records": [{"jam": "08:30", "aktivitas_atau_temuan": "Cek trafo", "status": "Normal",
                                   "tindak_lanjut": "-", "paraf": True, "field_flags": []} | row]}


def reader(direct, mapped, ocr=None):
    def result(data, content=""):
        return data if isinstance(data, CallResult) else CallResult(content, data, "stop", 1.0, 1, 1)

    class Fake:
        def __init__(self, s): pass
        def extract_vlm(self, *a, **k): return result(direct)
        def ocr_text(self, *a, **k): return ocr or result(None, "teks ocr")
        def map_text(self, *a, **k): return result(mapped)
    return Fake


DOWN = CallResult("", None, None, 0.1, None, None, error="APIConnectionError", transient=True)


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "logbook_01.jpg").write_bytes(jpeg_bytes())
    return tmp_path


def run(folder, *args, make_reader=None):
    return dl.main(["--dataset", str(folder), *args], make_reader or reader(page(), page()))


def edit(folder, page_id="logbook_01", check=(), **expected):
    path = folder / f"{page_id}.draft.json"
    d = json.loads(path.read_text())
    d["check"] = list(check)
    d["expected"] |= expected
    path.write_text(json.dumps(d))


def test_draft_lists_differences_and_doubts(folder):
    assert run(folder, make_reader=reader(page(field_flags=["Paraf:"]), page(jam="08:50"))) == 0
    d = json.loads((folder / "logbook_01.draft.json").read_text())
    assert d["profile"] == "logbook_operasional" and d["ocr_text"] == "teks ocr"
    assert d["check"] == [dl.CHECK_ALL, 'extracted_records[0].jam: pembacaan kedua "08:50"',
                          "extracted_records[0].paraf: ditandai model sebagai ragu [Pola 1]"]
    row = d["expected"]["extracted_records"][0]
    assert d["expected"]["header_context"]["tanggal"] == "2026-12-20"
    assert row["jam"] == "08:30" and row["tindak_lanjut"] is None and row["field_flags"] == []


def test_same_number_is_not_a_difference(folder):
    whole, decimal = page(), page()
    whole["page_number_detected"], decimal["page_number_detected"] = 4, 4.0
    run(folder, make_reader=reader(whole, decimal))
    assert json.loads((folder / "logbook_01.draft.json").read_text())["check"] == [dl.CHECK_ALL]


def test_different_row_counts_are_listed(folder):
    two = page()
    two["extracted_records"] *= 2
    run(folder, make_reader=reader(page(), two))
    check = json.loads((folder / "logbook_01.draft.json").read_text())["check"]
    assert any("jumlah baris 1 vs 2" in c for c in check)


def test_benchmark_ignores_drafts_until_accepted(folder, capsys):
    run(folder)
    assert bench.load_dataset(folder, None) == []
    assert dl.main(["--dataset", str(folder), "--accept", "logbook_01"]) == 1  # nobody checked it
    assert "belum dicek" in capsys.readouterr().out and not (folder / "logbook_01.json").exists()

    edit(folder)
    assert dl.main(["--dataset", str(folder), "--accept", "logbook_01"]) == 0
    assert not (folder / "logbook_01.draft.json").exists()
    assert json.loads((folder / "logbook_01.json").read_text()).keys() == {"profile", "expected"}
    items = bench.load_dataset(folder, None)
    assert [i["id"] for i in items] == ["logbook_01"]
    assert items[0]["expected"]["extracted_records"][0]["jam"] == "08:30"


def test_accept_checks_the_schema_and_rules(folder):
    run(folder)
    edit(folder, page_number_detected="empat")
    assert any("skema" in w for w in dl.accept(folder, "logbook_01", PROFILES, force=True))
    edit(folder, page_number_detected=4, header_context={"tanggal": "20 Des", "lokasi_atau_unit": None,
                                                         "petugas_piket": "Budi"})
    assert any("tanggal" in w for w in dl.accept(folder, "logbook_01", PROFILES))
    assert dl.accept(folder, "logbook_01", PROFILES, force=True) == []


def test_accept_reports_missing_and_broken_drafts(folder):
    assert "tidak ada" in dl.accept(folder, "logbook_09", PROFILES)[0]
    (folder / "logbook_01.draft.json").write_text("{rusak")
    assert "bukan JSON" in dl.accept(folder, "logbook_01", PROFILES)[0]


def test_existing_work_is_never_overwritten(folder):
    (folder / "logbook_01.draft.json").write_text("koreksi saya")
    (folder / "logbook_02.jpg").write_bytes(jpeg_bytes())
    (folder / "logbook_02.json").write_text("label saya")
    assert run(folder) == 0
    assert (folder / "logbook_01.draft.json").read_text() == "koreksi saya"
    assert (folder / "logbook_02.json").read_text() == "label saya"
    assert "sudah ada" in dl.accept(folder, "logbook_02", PROFILES)[0]


@pytest.mark.parametrize("make_reader", [reader(DOWN, page()), reader(page(), page(), ocr=DOWN), reader(page(), DOWN)])
def test_server_down_writes_nothing(folder, make_reader, capsys):
    assert run(folder, make_reader=make_reader) == 1
    assert "run_mac_server.sh" in capsys.readouterr().out
    assert not list(folder.glob("*.json"))


def test_unknown_book_and_unreadable_photo(folder, capsys):
    (folder / "belanja.jpg").write_bytes(jpeg_bytes())
    (folder / "logbook_00.jpg").write_bytes(b"rusak")
    assert run(folder) == 1
    out = capsys.readouterr().out
    assert "belanja.jpg: jenis buku tidak diketahui" in out and "logbook_00.jpg: file bukan gambar" in out
    assert (folder / "logbook_01.draft.json").exists()  # the others still get a draft
    assert run(folder, "--profile", "logbook_operasional", "belanja.jpg") == 0
    assert (folder / "belanja.draft.json").exists()


@pytest.mark.parametrize("stem, name", [("logbook_01", "logbook_operasional"), ("Kesehatan-3", "catatan_kesehatan"),
                                        ("notulensi_02", "notulensi_rapat"), ("smoke_logbook_01", None), ("IMG_1", None)])
def test_profile_from_file_name(stem, name):
    assert dl.guess_profile(stem, PROFILES) == name
