"""Pure logic: no database or broker needed."""

from datetime import datetime

import pytest

from app.adapters.broker import retry_step
from app.adapters.vlm import looks_like_loop, parse_cut_json
from app.domain.jobs import in_window, next_window_start, parse_window, retry_delay_s
from app.domain.validator import Issue, diff_leaves, review_gate


def test_schedule_window_across_midnight():
    w = parse_window("19:00-06:00")
    at = lambda hh, mm=0: datetime(2026, 12, 27, hh, mm)
    assert in_window(w, at(23)) and in_window(w, at(5, 59)) and in_window(w, at(19))
    assert not in_window(w, at(6)) and not in_window(w, at(12))
    assert next_window_start(w, at(12)) == at(19)
    assert next_window_start(w, at(20)) is None
    assert in_window(parse_window(""), at(12))
    with pytest.raises(ValueError):
        parse_window("malam")


def test_retry_backoff_and_steps():
    assert [retry_delay_s(n) for n in (1, 2, 3, 6, 9)] == [30, 60, 120, 600, 600]
    steps = (30, 60, 120, 300, 600)
    assert retry_step(steps, 30) == 30 and retry_step(steps, 45) == 60 and retry_step(steps, 9999) == 600


def test_review_gate_colors():
    assert review_gate([]) == "green"
    assert review_gate([Issue("a", "x", severity="warning")]) == "green"
    assert review_gate([Issue("a", "ragu", kind="doubt")]) == "yellow"
    assert review_gate([Issue("a", "ragu", kind="doubt"), Issue("b", "tanggal", kind="rule")]) == "red"
    assert review_gate([Issue("(proses)", "truncated", kind="process")]) == "red"


def test_loop_detector():
    assert looks_like_loop('{"catatan": "mulai ' + "Barang masuk gudang. " * 30)
    table = "\n".join(f"| {i} | 2026-12-{i:02d} | barang {i} masuk |" for i in range(1, 30))
    assert not looks_like_loop(table)
    assert not looks_like_loop("Nama: " + "." * 300)  # dotted leader on a form


@pytest.mark.parametrize("a, b, same", [
    (58.0, 58, True), (58, 58.0, True), (58.5, 58.5, True), ("Batuk  pilek", "batuk pilek", True), (None, None, True),
    (58.5, 58, False), (58, 59, False), (0, None, False), (0.0, False, False), (True, False, False), (1.0, True, False),
])
def test_two_readings_compared(a, b, same):
    row = lambda v: {"extracted_records": [{"nilai": v}]}  # noqa: E731
    assert diff_leaves(row(a), row(b)) == ([] if same else ["extracted_records[0].nilai"])


def test_a_cut_answer_keeps_what_was_finished():
    row, blank = '{"barang": "Kertas \\"A4\\" {", "harga": "5.000", "field_flags": []}', '{"barang": null, "harga": null, "field_flags": ["?"]}'
    start = '{"header_context": {"total": "5.000"}, "extracted_records": ['
    kept = {"barang": 'Kertas "A4" {', "harga": "5.000", "field_flags": []}
    assert parse_cut_json(start + ", ".join([row, *[blank] * 9]) + ', {"barang": nul') == {
        "header_context": {"total": "5.000"}, "extracted_records": [kept]}
    assert parse_cut_json(start + ", ".join([row] * 5) + ', {"bar')["extracted_records"] == [kept]
    other = row.replace("Kertas", "Map")
    assert len(parse_cut_json(start + ", ".join([row, other] * 9) + ', {"bar')["extracted_records"]) == 2
    assert parse_cut_json(start) == {"header_context": {"total": "5.000"}}
    assert parse_cut_json('{"header_context": {"total": "5.0') is None and parse_cut_json("") is None
