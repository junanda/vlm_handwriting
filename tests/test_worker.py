import asyncio
import dataclasses
import time
from datetime import datetime, timedelta

import app.entrypoints.worker as worker_mod
from app.adapters import broker
from app.adapters.db import pages
from app.entrypoints.worker import Worker, run_page

from .conftest import add_page, fake_envelope


async def wait_until(cond, timeout=20):
    for _ in range(int(timeout / 0.1)):
        if await cond():
            return True
        await asyncio.sleep(0.1)
    return False


async def all_finished(pool, ids):
    rows = await pages.get_pages(pool, ids)
    return all(rows[i]["status"] in ("done", "failed") for i in ids)


async def status_is(pool, pid, status):
    return (await pages.get_page(pool, pid))["status"] == status


def start(worker):
    return asyncio.create_task(worker.run())


async def stop(worker, task):
    worker.stop()
    await asyncio.wait_for(task, 10)


# run_page: the per-page decision, PostgreSQL only

async def test_done_page_stores_gate_and_envelope(pool, settings):
    pid = await add_page(pool)
    out = await run_page(settings, pool, lambda *a: fake_envelope("yellow", reasons=["x: ragu"]), pid)
    rec = await pages.get_page(pool, pid)
    assert out.result == "yellow"
    assert rec["status"] == "done" and rec["gate"] == "yellow" and rec["attempts"] == 1
    assert rec["review_reasons"] == ["x: ragu"] and rec["result"]["quality"]["latency_s"] == 1.5


async def test_finished_page_is_not_run_twice(pool, settings):
    pid = await add_page(pool)
    await run_page(settings, pool, lambda *a: fake_envelope(), pid)
    calls = []
    out = await run_page(settings, pool, lambda *a: calls.append(1) or fake_envelope(), pid, redelivered=True)
    assert out.result == "skipped" and calls == []


async def test_redelivery_takes_over_page_left_processing(pool, settings):
    pid = await add_page(pool)
    await pages.claim(pool, pid, False)  # a worker took it, then died
    assert (await run_page(settings, pool, lambda *a: fake_envelope(), pid)).result == "skipped"
    assert (await run_page(settings, pool, lambda *a: fake_envelope(), pid, redelivered=True)).result == "green"


async def test_page_error_retries_then_fails(pool, settings):
    pid = await add_page(pool)

    def broken(*a):
        raise OSError("cannot identify image file")

    results = [(await run_page(settings, pool, broken, pid)).result for _ in range(3)]
    rec = await pages.get_page(pool, pid)
    assert results == ["retry", "retry", "failed"]
    assert rec["status"] == "failed" and rec["gate"] == "red" and "cannot identify" in rec["error"]


async def test_runtime_down_does_not_use_up_tries(pool, settings):
    pid = await add_page(pool)
    for _ in range(5):
        assert (await run_page(settings, pool, lambda *a: fake_envelope(retryable=True), pid)).result == "retry"
    assert (await run_page(settings, pool, lambda *a: fake_envelope(), pid)).result == "green"
    assert (await pages.get_page(pool, pid))["attempts"] == 6


async def test_runtime_down_too_long_fails(pool, settings):
    pid = await add_page(pool)
    s = dataclasses.replace(settings, runtime_wait_h=0)
    out = await run_page(s, pool, lambda *a: fake_envelope(retryable=True), pid)
    assert out.result == "failed" and "tidak bisa dihubungi" in (await pages.get_page(pool, pid))["error"]


async def test_slow_page_goes_to_review(pool, settings):
    pid = await add_page(pool)
    s = dataclasses.replace(settings, page_timeout_s=0.3)
    out = await run_page(s, pool, lambda *a: time.sleep(1) or fake_envelope(), pid)
    rec = await pages.get_page(pool, pid)
    assert out.result == "red" and rec["status"] == "done" and "batas waktu" in rec["error"]


# Worker: RabbitMQ delivery, priority, concurrency, retries

async def test_one_page_at_a_time_high_priority_first(pool, channel, settings):
    seen, running, peak = [], 0, 0

    def process(path, profile, s, note):
        nonlocal running, peak
        running += 1
        peak = max(peak, running)
        seen.append(path)
        time.sleep(0.05)
        running -= 1
        return fake_envelope()

    ids = []
    for name, prio in [("n1", "normal"), ("n2", "normal"), ("h1", "high")]:
        ids.append(await add_page(pool, priority=prio, path=name))
        await broker.publish(channel, settings.queue_name, ids[-1], prio)
    w = Worker(settings, pool, process, tick_s=0.1)
    task = start(w)
    assert await wait_until(lambda: all_finished(pool, ids))
    await stop(w, task)
    assert seen == ["h1", "n1", "n2"] and peak == 1


async def test_high_priority_arriving_mid_queue_goes_next(pool, channel, settings):
    seen = []

    def process(path, profile, s, note):
        seen.append(path)
        time.sleep(0.3)
        return fake_envelope()

    ids = []
    for i in range(1, 5):
        ids.append(await add_page(pool, path=f"n{i}"))
        await broker.publish(channel, settings.queue_name, ids[-1], "normal")
    w = Worker(settings, pool, process, tick_s=0.1)
    task = start(w)
    assert await wait_until(lambda: status_is(pool, ids[0], "processing"))
    hid = await add_page(pool, priority="high", path="h1")
    await broker.publish(channel, settings.queue_name, hid, "high")
    assert await wait_until(lambda: all_finished(pool, ids + [hid]))
    await stop(w, task)
    assert seen == ["n1", "h1", "n2", "n3", "n4"]


async def test_retry_waits_in_delay_queue(pool, channel, settings, monkeypatch):
    monkeypatch.setattr(worker_mod, "retry_delay_s", lambda n: 1)
    calls = []

    def process(*a):
        calls.append(time.monotonic())
        return fake_envelope(retryable=len(calls) == 1)

    pid = await add_page(pool)
    await broker.publish(channel, settings.queue_name, pid, "normal")
    w = Worker(settings, pool, process, tick_s=0.1)
    task = start(w)
    assert await wait_until(lambda: all_finished(pool, [pid]))
    await stop(w, task)
    assert len(calls) == 2 and calls[1] - calls[0] >= 0.9  # waited in the 1 s TTL queue
    assert (await pages.get_page(pool, pid))["gate"] == "green"


async def test_unpublished_page_is_swept_into_queue(pool, channel, settings):
    pid = await add_page(pool)  # saved but never published, as if the API crashed
    await pool.execute("UPDATE pages SET created_at = now() - interval '5 minutes' WHERE page_id = $1", pid)
    w = Worker(settings, pool, lambda *a: fake_envelope(), tick_s=0.1, sweep_every_s=1)
    task = start(w)
    assert await wait_until(lambda: all_finished(pool, [pid]))
    await stop(w, task)
    assert (await pages.get_page(pool, pid))["enqueued_at"] is not None


async def test_unacked_page_is_redelivered_after_worker_stops(pool, channel, settings):
    pid = await add_page(pool)
    await broker.publish(channel, settings.queue_name, pid, "normal")
    w1 = Worker(settings, pool, lambda *a: time.sleep(2) or fake_envelope(), tick_s=0.1, grace_s=0)
    t1 = start(w1)
    assert await wait_until(lambda: status_is(pool, pid, "processing"))
    await stop(w1, t1)  # leaves without acking the page
    w2 = Worker(settings, pool, lambda *a: fake_envelope(), tick_s=0.1)
    t2 = start(w2)
    assert await wait_until(lambda: all_finished(pool, [pid]))
    await stop(w2, t2)
    assert (await pages.get_page(pool, pid))["gate"] == "green"


async def test_scheduled_mode_does_not_consume_outside_window(pool, channel, settings):
    now = datetime.now().astimezone()
    closed = f"{(now + timedelta(hours=2)):%H:%M}-{(now + timedelta(hours=3)):%H:%M}"
    s = dataclasses.replace(settings, schedule_window=closed)
    pid = await add_page(pool)
    await broker.publish(channel, s.queue_name, pid, "normal")
    w = Worker(s, pool, lambda *a: fake_envelope(), tick_s=0.1)
    task = start(w)
    await asyncio.sleep(1)
    assert w.consumer_tag is None and await status_is(pool, pid, "queued")
    assert await broker.waiting(channel, s.queue_name) == 1
    await stop(w, task)


# Boxes: looked for after the page is stored

async def run_with_finder(pool, channel, settings, gate, find, **changes):
    pid = await add_page(pool)
    await broker.publish(channel, settings.queue_name, pid, "normal")
    w = Worker(dataclasses.replace(settings, **changes), pool, lambda *a: fake_envelope(gate), find=find, tick_s=0.1)
    task = start(w)
    assert await wait_until(lambda: all_finished(pool, [pid]))
    await stop(w, task)  # waits for the finder
    log = await pool.fetch("SELECT stage, level, message FROM page_events WHERE page_id = $1 ORDER BY id", pid)
    return await pages.get_page(pool, pid), [tuple(e) for e in log]


async def test_boxes_are_stored_after_the_result(pool, channel, settings):
    at_start = []
    found = {"model": "m", "asked": 2, "boxes": {"header_context.tanggal": [0.1, 0.1, 0.2, 0.2]}}

    def find(path, profile, result, s):
        at_start.append((path, profile["profile_name"], result["quality"]["latency_s"]))
        return found

    rec, log = await run_with_finder(pool, channel, settings, "yellow", find)
    assert at_start == [(rec["path"], "logbook_operasional", 1.5)]
    assert rec["locations"] == found and rec["status"] == "done" and rec["gate"] == "yellow"
    assert log[-2][0] == "done" and log[-1] == ("locate", "info", "letak 1 dari 2 isian ditemukan")


async def test_failing_to_find_boxes_changes_nothing_else(pool, channel, settings):
    def broken(*a):
        raise ValueError("isi halaman")

    rec, log = await run_with_finder(pool, channel, settings, "red", broken)
    assert (rec["status"], rec["gate"], rec["error"], rec["locations"]) == ("done", "red", None, None)
    assert rec["result"]["quality"]["latency_s"] == 1.5 and rec["attempts"] == 1
    assert log[-1] == ("locate", "warning", "letak isian tidak dicari: ValueError")


async def test_no_boxes_when_turned_off(pool, channel, settings):
    calls = []
    rec, _ = await run_with_finder(pool, channel, settings, "yellow", lambda *a: calls.append(1), locate_fields=False)
    assert calls == [] and rec["locations"] is None and rec["locate_tries"] == 0


FOUND = {"model": "m", "asked": 0, "boxes": {}}


async def read_earlier(pool, n):
    ids = []
    for _ in range(n):
        ids.append(await add_page(pool))
        await pages.finish(pool, ids[-1], status="done", gate="green", result=fake_envelope())
    return ids


async def test_green_and_earlier_pages_get_boxes_once_the_queue_is_empty(pool, channel, settings):
    earlier, order = await read_earlier(pool, 2), []
    gone = (await read_earlier(pool, 1))[0]
    await pool.execute("UPDATE pages SET photo_deleted_at = now() WHERE page_id = $1", gone)
    fresh = await add_page(pool)
    await broker.publish(channel, settings.queue_name, fresh, "normal")

    def process(path, *a):
        order.append(("read", path))
        return fake_envelope("green")

    def find(path, *a):
        order.append(("find", path))
        return FOUND

    w = Worker(settings, pool, process, find=find, tick_s=0.1)
    task = start(w)

    async def all_located():
        rows = await pages.get_pages(pool, [*earlier, fresh])
        return all(r["locations"] == FOUND for r in rows.values())

    assert await wait_until(all_located)
    await stop(w, task)
    assert order[0] == ("read", f"/photos/{fresh}.jpg") and len(order) == 4  # each page once
    assert (await pages.get_page(pool, gone))["locations"] is None


async def test_new_photo_goes_before_the_rest_of_the_earlier_pages(pool, channel, settings):
    await read_earlier(pool, 4)
    order = []

    def find(path, *a):
        order.append("find")
        time.sleep(0.5)
        return FOUND

    w = Worker(settings, pool, lambda *a: order.append("read") or fake_envelope(), find=find, tick_s=0.1)
    task = start(w)

    async def busy():
        return bool(order)

    assert await wait_until(busy)
    fresh = await add_page(pool)
    await broker.publish(channel, settings.queue_name, fresh, "normal")
    assert await wait_until(lambda: all_finished(pool, [fresh]))
    await stop(w, task)
    assert "read" in order[:3]


async def test_a_page_is_tried_three_times_but_not_while_the_server_is_down(pool, settings):
    [pid] = await read_earlier(pool, 1)

    async def attempt(error):
        def find(*a):
            raise error
        await pool.execute("UPDATE pages SET locate_at = NULL")
        rec = await pages.claim_unlocated(pool)
        return rec and await worker_mod.mark_fields(settings, pool, find, rec)

    for _ in range(4):
        assert await attempt(worker_mod.NotLocated("mati", server_down=True)) is False
    for _ in range(3):
        assert await attempt(worker_mod.NotLocated("kosong")) is True
    assert await attempt(ValueError()) is None  # given up
    assert (await pages.get_page(pool, pid))["locate_tries"] == 3


async def test_two_workers_do_not_look_at_the_same_page(pool):
    ids = await read_earlier(pool, 2)
    got = [await pages.claim_unlocated(pool) for _ in range(3)]
    assert {str(r["page_id"]) for r in got[:2]} == set(ids) and got[2] is None
