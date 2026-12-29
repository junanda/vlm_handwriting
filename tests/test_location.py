import dataclasses

import pytest

from app.adapters.schema_registry import get_profile
from app.config import get_settings
from app.domain.location import Piece, Target, locate, pieces, targets
from app.domain.reading import CallResult
from app.services.locating import NotLocated, locate_page


def piece(x, y, text, w=0.1, h=0.02):
    return Piece((x, y, x + w, y + h), text)


def table(*rows, slope=0.0):
    """One line per row, pieces 0.2 apart; `slope` tilts the page."""
    return [piece(0.05 + 0.2 * c, 0.2 + 0.06 * r + slope * 0.2 * c, text) for r, row in enumerate(rows) for c, text in enumerate(row)]


def row(i, **values):
    return [Target(f"extracted_records[{i}].{k}", k, v, i) for k, v in values.items()]


def test_pieces_reads_a_cut_off_answer_and_drops_impossible_boxes():
    answer = """[{"bbox_2d": [10, 20, 110, 40], "text_content": "Jam \\"07:00\\""},
      {"bbox_2d": [500, 20, 400, 40], "text_content": "terbalik"}, {"bbox_2d": [10, 20, 1200, 40], "text_content": "keluar"},
      {"bbox_2d": [10, 60, 110, 80], "text_content": "Normal"}, {"bbox_2d": [10, 90, 1"""
    assert [(p.text, p.box) for p in pieces(answer)] == [('Jam "07:00"', (0.01, 0.02, 0.11, 0.04)), ("Normal", (0.01, 0.06, 0.11, 0.08))]


@pytest.mark.parametrize("slope", [0.0, 0.04, -0.05])
def test_repeated_values_stay_in_their_own_row_on_a_tilted_page(slope):
    found = table(["Jam", "Aktivitas", "Status"], ["07:00", "Cek oli", "Normal"], ["08:00", "Cek oli", "Normal"],
                  ["09:00", "Cek oli", "Normal"], slope=slope)
    asked = [t for i in range(3) for t in row(i, jam=f"0{7 + i}:00", aktivitas="Cek oli", status="Normal")]
    got = locate(asked, found)
    assert len(got) == 9
    for i in range(3):
        for c, key in enumerate(("jam", "aktivitas", "status")):
            assert got[f"extracted_records[{i}].{key}"] == pytest.approx(found[3 + 3 * i + c].box, abs=1e-3)


def test_misread_value_is_found_and_absent_value_gets_no_box():
    found = table(["07:00", "Cek suhu trafo", "Normal"], ["08:00", "Bersihkan panel", "Selesai"])
    asked = row(0, jam="07:00", aktivitas="Cek suhu trafo") + row(1, jam="08:0?", aktivitas="Bersihkon pamel", paraf="Budi Santoso")
    got = locate(asked, found)
    assert got["extracted_records[1].aktivitas"] == pytest.approx(found[4].box, abs=1e-3)
    assert got["extracted_records[1].jam"] == pytest.approx(found[3].box, abs=1e-3)
    assert "extracted_records[1].paraf" not in got


def test_date_as_written_and_part_of_a_line():
    found = [piece(0.1, 0.1, "Tanggal : 5/12/2026", w=0.4), piece(0.1, 0.2, "TD 120/80 BB 58 kg", w=0.4)]
    got = locate([Target("header_context.tanggal", "tanggal", "2026-12-05"), *row(0, tekanan_darah="120/80", berat="58.0")], found)
    assert got["header_context.tanggal"][0] > 0.2  # not the label
    pressure, weight = got["extracted_records[0].tekanan_darah"], got["extracted_records[0].berat"]
    assert pressure[1] == weight[1] == 0.2 and pressure[2] <= weight[0] + 0.03


def test_short_value_only_matches_a_word_of_its_own():
    assert locate(row(0, umur="12"), [piece(0.1, 0.1, "12:30"), piece(0.1, 0.2, "120/80")]) == {}
    assert locate(row(0, umur="12"), [piece(0.1, 0.2, "umur 12 th")])
    assert locate([], [piece(0, 0, "a")]) == locate(row(0, umur="12"), []) == {}


DATA = {"header_context": {"tanggal": "2026-03-02", "lokasi_atau_unit": None, "petugas_piket": "Ani"},
        "extracted_records": [{"jam": "07:00", "aktivitas_atau_temuan": "Cek oli", "paraf": True, "field_flags": ["jam"]}]}


def test_only_fields_with_text_are_looked_for():
    asked = targets(DATA, get_profile("logbook_operasional")["output_schema"])
    assert [t.path for t in asked] == ["header_context.tanggal", "header_context.petugas_piket",
                                       "extracted_records[0].jam", "extracted_records[0].aktivitas_atau_temuan"]


def reader(content, error=None):
    class Fake:
        def __init__(self, s): Fake.timeout = s.vlm_timeout_s
        def find_writing(self, path): return CallResult(content, None, "stop", 1.0, 1, 1, error=error)
    return Fake


def test_locate_page_keeps_a_truncated_answer_and_reports_a_failed_one():
    s = dataclasses.replace(get_settings(), locate_timeout_s=7)
    fake = reader('[{"bbox_2d": [10, 20, 110, 40], "text_content": "07:00"}, {"bbox', error="output truncated")
    got = locate_page("x.jpg", get_profile("logbook_operasional"), DATA, s, make_reader=fake)
    assert got["asked"] == 4 and got["boxes"] == {"extracted_records[0].jam": [0.01, 0.02, 0.11, 0.04]}
    assert fake.timeout == 7
    with pytest.raises(NotLocated, match="gagal menjawab"):
        locate_page("x.jpg", get_profile("logbook_operasional"), DATA, s, make_reader=reader("", error="APITimeoutError: isi"))


@pytest.mark.parametrize("error, down", [("APIConnectionError: x", True), ("APITimeoutError: x", False)])
def test_server_that_is_down_is_told_apart_from_a_page_that_takes_too_long(error, down):
    fake = reader("", error)
    fake.find_writing = lambda self, path: CallResult("", None, None, 1.0, None, None, error=error, transient=True)
    with pytest.raises(NotLocated) as e:
        locate_page("x.jpg", get_profile("logbook_operasional"), DATA, get_settings(), make_reader=fake)
    assert e.value.server_down is down
