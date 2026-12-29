import copy
from datetime import datetime, timedelta

import pytest

from app.adapters.db import events, pages
from app.domain.accuracy import compare
from app.entrypoints.worker import run_page
from app.services import stats

from .conftest import add_page, fake_envelope
from .test_admin import admin, reviewer  # noqa: F401 (fixtures)
from .test_pipeline import LOGBOOK
from .test_review import done_page, sampled, uuid_where


def row(jam, isi="Cek trafo", **more):
    return {"jam": jam, "aktivitas_atau_temuan": isi, "tindak_lanjut": None, "paraf": True, "field_flags": ["jam"], **more}


def page(*rows, **header):
    return {"header_context": header, "extracted_records": list(rows)}


@pytest.mark.parametrize("read, reviewed, expected", [
    (page(row("08:30"), unit="GI"), page(row("08:30"), unit="GI"), (4, 4)),  # empty fields and flags do not count
    (page(row("08:30", "cek  TRAFO")), page(row("08:30")), (3, 3)),  # case and spacing are not misreadings
    (page(row("08:30", berat=58.0)), page(row("08:30", berat=58)), (4, 4)),
    (page(row("08:80")), page(row("08:30")), (2, 3)),
    (page(row("08:30")), page(row("08:30", tindak_lanjut="Lapor")), (3, 4)),  # missed
    (page(row("08:30", tindak_lanjut="Lapor")), page(row("08:30")), (3, 4)),  # made up
    (page(unit=None), page(unit=""), (0, 0)),
    (page(peserta=["A", "B"]), page(peserta=["A", "C"]), (0, 1)),  # a list of names is one field
    ({"header_context": None, "extracted_records": None}, page(row("08:30")), (0, 3)),
])
def test_accuracy_of_one_page(read, reviewed, expected):
    assert compare(read, reviewed) == expected


@pytest.mark.parametrize("missing", [0, 1, 2])
def test_an_added_or_removed_row_only_costs_itself(missing):
    full = [row("08:00", "a"), row("09:00", "b"), row("10:00", "c")]
    some = [r for i, r in enumerate(full) if i != missing]
    assert compare(page(*some), page(*full)) == (6, 9)
    assert compare(page(*full), page(*some)) == (6, 9)


def test_days_start_at_local_midnight():
    now = datetime.now().astimezone()
    days = stats.day_starts(now)
    assert len(days) == 7 and days == sorted(days) and days[-1] <= now < days[-1] + timedelta(days=1, hours=2)
    assert all((d.hour, d.minute) == (0, 0) and d.tzinfo for d in days)


async def get(client):
    r = await client.get("/v1/admin/stats")
    assert r.status_code == 200
    return r.json()


async def set_time(pool, page_id, column, value):
    await pool.execute(f"UPDATE pages SET {column} = $2 WHERE page_id = $1", page_id, value)


async def test_empty_database(admin):  # noqa: F811
    r = await get(admin)
    assert r["processed"]["total"] == r["processed"]["previous"] == 0 and len(r["processed"]["by_day"]) == 7
    assert r["accuracy"] == {"pages": 0, "correct": 0, "fields": 0}
    assert r["ocr_confidence"]["mean"] is None and 0 < r["ocr_confidence"]["limit"] < 1
    assert set(r["workflow"].values()) == {0} and r["stages"] == []


async def test_pages_are_counted_on_the_day_they_were_read(admin, pool, settings):  # noqa: F811
    now = datetime.now().astimezone()
    days = stats.day_starts(now)
    for gate, at in [("green", days[0]), ("red", days[1] - timedelta(seconds=1)), ("yellow", days[1]), ("green", now),
                     ("green", days[0] - timedelta(days=7)),  # the week before starts here
                     ("green", days[0] - timedelta(seconds=1)),  # a week ago, but later than this hour
                     ("green", days[0] - timedelta(days=7, seconds=1))]:
        await set_time(pool, await done_page(pool, settings, gate), "finished_at", at)
    await done_page(pool, settings, "red", status="failed")
    p = (await get(admin))["processed"]
    assert p["gates"] == {"green": 2, "yellow": 1, "red": 1} and p["total"] == 4
    first, second, *_, last = p["by_day"]
    assert first == {"date": days[0].date().isoformat(), "green": 1, "yellow": 0, "red": 1}
    assert second["yellow"] == 1 and last["green"] == 1 and last["date"] == now.date().isoformat()
    assert p["previous"] == 1


async def test_every_page_is_in_one_step(admin, pool, settings):  # noqa: F811
    below = 256 * settings.review_sample_pct / 100
    await add_page(pool)
    await pages.claim(pool, await add_page(pool), False)
    await done_page(pool, settings, "yellow")
    await done_page(pool, settings, "red")
    await done_page(pool, settings, "green", page_id=uuid_where(lambda u: sampled(u, below)))
    await done_page(pool, settings, "green", page_id=uuid_where(lambda u: not sampled(u, below)))
    await done_page(pool, settings, "red", status="failed")
    late = await add_page(pool)  # past the time limit: done, red, nothing read
    await pages.finish(pool, late, status="done", gate="red", error="melebihi batas waktu")
    for status in ("approved", "rephoto"):
        await set_time(pool, await done_page(pool, settings, "red"), "review_status", status)
    old = await done_page(pool, settings, "red")
    await set_time(pool, old, "created_at", datetime.now().astimezone() - timedelta(days=9))

    r = await get(admin)
    assert r["pipeline"] == {"reading": 2, "review": 3, "approved": 1, "accepted": 1}
    assert r["exceptions"] == {"doubtful": 1, "broken_rules": 1, "unread": 2, "rephoto": 1}
    assert r["workflow"] == {"received": 10, "done": 2, "running": 5, "stuck": 3}


async def test_accuracy_compares_with_what_was_approved(reviewer, pool, settings):  # noqa: F811
    fixed = copy.deepcopy(LOGBOOK)
    fixed["header_context"]["petugas_piket"] = "Budi S."
    pid = await done_page(pool, settings, "yellow", data=LOGBOOK)
    r = await reviewer.post(f"/v1/review/pages/{pid}",
                            json={"decision": "approve", "data": fixed, "version": 0, "accept_issues": True})
    assert r.status_code == 200, r.text
    assert (await get(reviewer))["accuracy"] == {"pages": 1, "correct": 6, "fields": 7}
    await set_time(pool, pid, "reviewed_at", datetime.now().astimezone() - timedelta(days=8))
    assert (await get(reviewer))["accuracy"]["pages"] == 0


async def test_reviewer_only_counts_own_projects(reviewer, pool, settings):  # noqa: F811
    await done_page(pool, settings, "yellow")
    other = await done_page(pool, settings, "yellow", profile="catatan_kesehatan")
    await set_time(pool, other, "ocr_confidence", 0.5)
    await events.record(pool, other, "catatan_kesehatan", "ocr", duration_s=9)
    r = await get(reviewer)
    assert r["processed"]["total"] == r["workflow"]["received"] == 1
    assert r["ocr_confidence"]["pages"] == 0 and r["stages"] == []


async def test_worker_stores_confidence_and_time_per_stage(admin, pool, settings):  # noqa: F811
    def process(confidence, doubts, seconds):
        def run(path, profile, s, note):
            note("ocr", seconds)
            note("map", 60, "error", "APITimeoutError")  # a failed call says nothing about the usual time
            envelope = fake_envelope()
            if confidence:
                envelope["quality"] |= {"ocr_confidence": confidence, "ocr_doubts": doubts}
            return envelope
        return run

    first = await add_page(pool)
    await set_time(pool, first, "created_at", datetime.now().astimezone() - timedelta(seconds=40))
    await run_page(settings, pool, process(0.8, 2, 4), first)
    assert await pool.fetchval("SELECT ocr_confidence FROM pages WHERE page_id = $1", first) == 0.8
    await run_page(settings, pool, process(0.9, 0, 6), await add_page(pool))
    await run_page(settings, pool, process(None, 0, 5), await add_page(pool))  # Pola 1

    r = await get(admin)
    o = r["ocr_confidence"]
    assert (o["mean"], o["pages"], o["doubtful_pages"]) == (0.85, 2, 1)
    stages = {x["stage"]: x["seconds"] for x in r["stages"]}
    assert list(stages) == ["waiting", "ocr"] and stages["ocr"] == 5 and 13 <= stages["waiting"] <= 20
