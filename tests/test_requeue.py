import dataclasses
import uuid
from datetime import timedelta

import pytest

from app.adapters.db import audit, pages
from app.entrypoints.worker import Worker, run_page
from app.services import requeue

from .conftest import add_page, fake_envelope
from .test_admin import admin, login, reviewer  # noqa: F401
from .test_review import LOGBOOK, done_page
from .test_worker import all_finished, start, stop, wait_until

URL = "/v1/admin/pages/requeue"


async def timed_out(pool, settings):
    pid = await done_page(pool, settings, gate="red", reasons=["(proses): melebihi batas waktu"])
    await pool.execute("UPDATE pages SET result = NULL, error = 'melebihi batas waktu' WHERE page_id = $1", pid)
    return pid


async def failed(pool, settings):
    return await done_page(pool, settings, gate="red", status=pages.FAILED)


async def test_only_pages_without_result_and_decision_are_read_again(admin, pool, settings):
    unread = {await failed(pool, settings), await timed_out(pool, settings)}
    read = await done_page(pool, settings, gate="red")
    decided, gone = await failed(pool, settings), await failed(pool, settings)
    await pool.execute("UPDATE pages SET review_status = 'approved' WHERE page_id = $1", decided)
    await pool.execute("UPDATE pages SET photo_deleted_at = now() WHERE page_id = $1", gone)
    listed = (await admin.get("/v1/admin/unread")).json()
    assert {p["page_id"] for p in listed["items"]} == unread and listed["total"] == 2
    assert (await admin.post(URL, json={"page_ids": [read, decided, gone]})).status_code == 409
    assert (await admin.post(URL, json={})).json() == {"queued": 2, "remaining": 0}
    rows = await pages.get_pages(pool, [*unread, read, decided, gone])
    assert {i for i, r in rows.items() if r["status"] == "queued"} == unread
    assert all(rows[i]["enqueued_at"] and rows[i]["gate"] is None and rows[i]["error"] is None for i in unread)
    log, _ = await audit.search(pool, action="requeue")
    assert {(e["actor"], e["page_id"]) for e in log} == {("kepala", i) for i in unread}
    assert (await admin.post(URL, json={})).status_code == 409  # pressed twice


async def test_a_page_is_read_after_it_was_requeued(admin, pool, channel, settings):
    pid, down = await add_page(pool, path="/photos/a.jpg"), True

    def read(*a):
        if down:
            raise OSError("server mati")
        return fake_envelope()

    s = dataclasses.replace(settings, max_tries=1)
    assert (await run_page(s, pool, read, pid)).result == "failed"
    down = False
    assert (await admin.post(URL, json={"page_ids": [pid]})).status_code == 200
    worker = Worker(s, pool, read, tick_s=0.1)
    task = start(worker)
    try:
        assert await wait_until(lambda: all_finished(pool, [pid]))
    finally:
        await stop(worker, task)
    rec = await pages.get_page(pool, pid)
    assert (rec["gate"], rec["attempts"], rec["error"]) == ("green", 2, None)
    stages = [e["stage"] for e in (await admin.get(f"/v1/admin/pages/{pid}/events")).json()]
    assert stages[stages.index("failed") + 1:][:2] == ["queued", "started"]


async def test_the_wait_for_a_model_server_starts_over(admin, pool, settings):
    pid = await failed(pool, settings)
    await pool.execute("UPDATE pages SET created_at = now() - interval '30 days' WHERE page_id = $1", pid)
    await admin.post(URL, json={"page_ids": [pid]})
    down = lambda *a: fake_envelope() | {"quality": {"retryable": True}}  # noqa: E731
    assert (await run_page(settings, pool, down, pid)).result == "retry"


async def test_when_the_broker_is_down_the_worker_publishes_later(pool, settings):
    pid = await failed(pool, settings)
    await pool.execute("UPDATE pages SET created_at = now() - interval '1 day' WHERE page_id = $1", pid)
    assert (await requeue.requeue(settings, pool, None, "kepala"))["queued"] == 1  # no channel: publishing fails
    assert await pages.unpublished(pool, timedelta(minutes=1)) == []  # the API may still be busy with it
    assert [str(r["page_id"]) for r in await pages.unpublished(pool, timedelta(0))] == [pid]


async def test_a_form_opened_before_is_refused(admin, pool, settings):
    pid = await failed(pool, settings)
    decision = {"decision": "approve", "data": LOGBOOK, "version": 0, "accept_issues": True}
    await admin.post(URL, json={"page_ids": [pid]})
    assert (await admin.post(f"/v1/review/pages/{pid}", json=decision)).status_code == 409  # waiting for its turn
    await run_page(settings, pool, lambda *a: fake_envelope(), pid)
    r = await admin.post(f"/v1/review/pages/{pid}", json=decision)
    assert r.status_code == 409 and "dibaca ulang" in r.json()["detail"]["message"]
    assert (await admin.post(f"/v1/review/pages/{pid}", json=decision | {"version": 1})).status_code == 200


async def test_in_batches(admin, pool, settings, monkeypatch):
    monkeypatch.setattr(requeue, "BATCH", 2)
    for _ in range(3):
        await failed(pool, settings)
    assert (await admin.post(URL, json={})).json() == {"queued": 2, "remaining": 1}


@pytest.mark.parametrize("body, status", [({"page_ids": []}, 422), ({"page_id": "x"}, 422), ({"page_ids": ["x"]}, 422),
                                          ({"page_ids": [str(uuid.uuid4())]}, 409)])
async def test_bad_requests(admin, pool, settings, body, status):
    await failed(pool, settings)
    assert (await admin.post(URL, json=body)).status_code == status


async def test_admins_only(reviewer, pool, settings):
    pid = await failed(pool, settings)
    assert (await reviewer.post(URL, json={"page_ids": [pid]})).status_code == 403
