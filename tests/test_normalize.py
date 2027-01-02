import pytest

from app.adapters.schema_registry import get_profile
from app.domain.normalize import normalize
from app.domain.validator import review_gate, validate

LOGBOOK = get_profile("logbook_operasional")
HEALTH = get_profile("catatan_kesehatan")


def logbook(header=None, **row):
    return {
        "document_type": "logbook_harian_teknisi", "page_number_detected": 1,
        "header_context": {"tanggal": "2026-12-20", "lokasi_atau_unit": "Gardu", "petugas_piket": "Budi"} | (header or {}),
        "extracted_records": [{"jam": "08:30", "aktivitas_atau_temuan": "Cek trafo", "status": "Normal",
                               "tindak_lanjut": None, "paraf": True, "field_flags": []} | row],
    }


def row_of(data, profile=LOGBOOK):
    return normalize(data, profile)["extracted_records"][0]


@pytest.mark.parametrize("written", ["-", " - ", "--", "–", "—", "TL: -", "TL:-", "Tindak lanjut: -", "null"])
def test_a_dash_means_empty(written):
    assert row_of(logbook(tindak_lanjut=written))["tindak_lanjut"] is None
    assert normalize(logbook({"lokasi_atau_unit": written}), LOGBOOK)["header_context"]["lokasi_atau_unit"] is None


@pytest.mark.parametrize("written", ["Ganti - besok", "- Ganti lampu", "-5", "Suhu: -5", "TL: besok", "?", "TL:", "12: -", ""])
def test_other_text_is_kept(written):
    assert row_of(logbook(tindak_lanjut=written))["tindak_lanjut"] == written


def test_dash_stays_where_the_schema_needs_text():
    data = {"document_type": "notulensi_rapat", "header_context": {"peserta": ["-"]},
            "extracted_records": [{"jenis": "-", "isi": "Anggaran", "pic": "-", "tenggat": "-"}]}
    out = normalize(data, get_profile("notulensi_rapat"))
    assert out["header_context"]["peserta"] == ["-"]
    assert out["extracted_records"][0] == {"jenis": "-", "isi": "Anggaran", "pic": None, "tenggat": None, "field_flags": []}


def test_dash_in_a_required_field_goes_to_review():
    data = normalize(logbook({"petugas_piket": "-"}), LOGBOOK)
    report = validate(data, LOGBOOK)
    assert report.review_reasons == ["header_context.petugas_piket: kosong (wajib diisi)"]
    assert review_gate(report.issues) == "red"


@pytest.mark.parametrize("flag, name", [
    ("paraf", "paraf"), ("Paraf: ~/-", "paraf"), ("Paraf:", "paraf"), ("Tindak lanjut", "tindak_lanjut"),
    ("extracted_records[0].jam", "jam"), ("aktivitas_atau_temuan", "aktivitas_atau_temuan"),
    ("tulisan pudar", "tulisan pudar"), ("field lain: x", "field lain: x"),  # no such field: kept as written
])
def test_flags_use_field_names(flag, name):
    data = normalize(logbook(field_flags=[flag]), LOGBOOK)
    assert data["extracted_records"][0]["field_flags"] == [name]
    assert validate(data, LOGBOOK).review_reasons == [f"extracted_records[0].{name}: ditandai model sebagai ragu"]


def test_same_field_is_flagged_once():
    assert row_of(logbook(field_flags=["Paraf: ~", "paraf", "jam"]))["field_flags"] == ["paraf", "jam"]


def test_input_is_not_changed_and_twice_is_the_same():
    data = logbook(tindak_lanjut="-", field_flags=["Paraf:"])
    once = normalize(data, LOGBOOK)
    assert data["extracted_records"][0]["tindak_lanjut"] == "-"
    assert normalize(once, LOGBOOK) == once


@pytest.mark.parametrize("profile", [LOGBOOK, HEALTH])
@pytest.mark.parametrize("data", [None, {}, {"header_context": None, "extracted_records": None}])
def test_missing_output(profile, data):
    assert normalize(data, profile)["extracted_records"] == []
