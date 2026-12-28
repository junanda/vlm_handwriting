"""Pure logic: no database or broker needed."""

from datetime import datetime

import pytest

from app.adapters.broker import retry_step
from app.adapters.vlm import looks_like_loop
from app.domain.jobs import in_window, next_window_start, parse_window, retry_delay_s
from app.domain.validator import Issue, review_gate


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
