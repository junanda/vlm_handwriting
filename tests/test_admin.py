import asyncio
import dataclasses
import json
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest
import uvicorn

from app.adapters import broker, health
from app.adapters.db import events, pages, users
from app.adapters.db.feed import PageFeed
from app.adapters.schema_registry import get_profile
from app.config import get_settings, model_settings, safe_url
from app.domain.events import kind_of
from app.domain.reading import CallResult
from app.domain.sampling import is_sampled, sample_below
from app.entrypoints import admin_routes
from app.entrypoints.api import create_app
from app.entrypoints.worker import Worker, run_page
from app.services import monitor, pipeline, retention

from .conftest import add_page, fake_envelope, jpeg_bytes
from .test_pipeline import LOGBOOK, FakeClient
from .test_review import PW, done_page, sampled, uuid_where
from .test_worker import all_finished, start, stop, wait_until

HEADERS = {"X-Requested-With": "dashboard"}


async def login(client, pool, name="rina", role="reviewer", projects=("logbook_operasional",)):
    await users.add_user(pool, name, PW, role, list(projects))
    assert (await client.post("/v1/review/login", json={"username": name, "password": PW})).status_code == 200
    return client


@pytest.fixture
async def reviewer(client, pool):
    return await login(client, pool)


@pytest.fixture
async def admin(client, pool):
    return await login(client, pool, "kepala", "admin", ())


def upload(client, profile="logbook_operasional", data=None, headers=HEADERS):
    return client.post("/v1/admin/pages", headers=headers, data={"profile": profile},
                       files={"file": ("a.jpg", data or jpeg_bytes(), "image/jpeg")})


# access

@pytest.mark.parametrize("path", ["pages", f"pages/{uuid.uuid4()}/events", "overview", "stats", "stream", "health", "logs", "config",
                                  "audit", "audit/actors", "audit/verify", "unread"])
async def test_every_endpoint_needs_login(client, path):
    assert (await client.get(f"/v1/admin/{path}")).status_code == 401
    assert (await upload(client)).status_code == 401


@pytest.mark.parametrize("path", ["health", "logs", "config", "audit", "audit/actors", "audit/verify", "unread"])
async def test_system_endpoints_are_for_admins(reviewer, path):
    assert (await reviewer.get(f"/v1/admin/{path}")).status_code == 403


async def test_reviewer_only_sees_own_projects(reviewer, pool, settings):
    mine = await done_page(pool, settings, "red")
    other = await done_page(pool, settings, "red", profile="catatan_kesehatan")
    body = (await reviewer.get("/v1/admin/pages")).json()
    assert [i["page_id"] for i in body["items"]] == [mine] and body["total"] == 1
    assert (await reviewer.get("/v1/admin/pages?profile=catatan_kesehatan")).json() == {"items": [], "total": 0}
    assert (await reviewer.get(f"/v1/admin/pages/{other}/events")).status_code == 404
    o = (await reviewer.get("/v1/admin/overview")).json()
    assert o["pages"] == {"done": 1} and o["gates"]["red"] == 1 and o["todo"] == {"red": 1, "yellow": 0, "green": 0}


# upload

async def test_upload_queues_the_page_and_logs_who_sent_it(reviewer, pool, channel, settings):
    r = await upload(reviewer)
    pid = r.json()["page_id"]
    assert r.status_code == 202 and r.json()["duplicate"] is False
    assert await broker.waiting(channel, settings.queue_name) == 1
    again = await upload(reviewer)
    assert again.status_code == 200 and again.json()["duplicate"] and again.json()["page_id"] == pid
    log = await pool.fetch("SELECT actor, page_id, detail FROM audit_log WHERE action = 'upload' ORDER BY id")
    assert [(e["actor"], str(e["page_id"]), e["detail"]) for e in log] == [
        ("rina", pid, {"duplicate": False}), ("rina", pid, {"duplicate": True})]
    timeline = (await reviewer.get(f"/v1/admin/pages/{pid}/events")).json()
    assert [e["stage"] for e in timeline] == ["received", "queued"]


async def test_twenty_files_one_of_them_a_pdf(reviewer, channel, settings):
    """PRD 5.1: 19 are queued, the PDF is refused with a clear reason."""
    files = [jpeg_bytes() + bytes([i]) for i in range(19)] + [b"%PDF-1.4 bukan foto"]
    replies = await asyncio.gather(*(upload(reviewer, data=f) for f in files))
    assert [r.status_code for r in replies] == [202] * 19 + [415] and replies[-1].json()["detail"]
    assert await broker.waiting(channel, settings.queue_name) == 19


async def test_upload_refusals(reviewer, settings):
    assert (await upload(reviewer, headers={})).status_code == 403  # what a cross-site form would send
    assert (await upload(reviewer, profile="catatan_kesehatan")).status_code == 422
    assert (await upload(reviewer, profile="tidak_ada")).status_code == 422
    assert (await upload(reviewer, data=b"%PDF-1.4")).status_code == 415
    assert not list(settings.upload_dir.iterdir())


# list

async def test_asking_for_a_page_of_another_project_finds_nothing(reviewer, pool, settings):
    other = await done_page(pool, settings, "red", profile="catatan_kesehatan")
    assert (await reviewer.get(f"/v1/admin/pages?page_id={other}")).json()["total"] == 0


async def test_filters_and_paging(admin, pool, settings):
    ids = {g: await done_page(pool, settings, g) for g in ("green", "yellow", "red")}
    failed = await done_page(pool, settings, "red", status="failed")
    queued = await add_page(pool)
    await pool.execute("UPDATE pages SET review_status = 'approved' WHERE page_id = $1", ids["yellow"])
    await pool.execute("UPDATE pages SET created_at = now() - interval '10 days' WHERE page_id = $1", ids["green"])

    async def found(**params):
        body = (await admin.get("/v1/admin/pages", params=params)).json()
        assert body["total"] == len(body["items"])
        return {i["page_id"] for i in body["items"]}

    assert await found() == {*ids.values(), failed, queued}
    assert await found(status="failed") == {failed}
    assert await found(gate="red") == {ids["red"], failed}
    assert await found(review="approved") == {ids["yellow"]}
    assert ids["yellow"] not in await found(review="none")
    week_ago = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
    assert await found(page_id=[ids["red"], queued]) == {ids["red"], queued}
    assert await found(until=week_ago) == {ids["green"]}
    assert ids["green"] not in await found(since=week_ago)

    first = (await admin.get("/v1/admin/pages?limit=2")).json()
    rest = (await admin.get("/v1/admin/pages?limit=200&offset=2")).json()
    assert first["total"] == 5 and len(first["items"]) == 2 and len(rest["items"]) == 3
    assert not {i["page_id"] for i in first["items"]} & {i["page_id"] for i in rest["items"]}
    assert first["items"][0].keys().isdisjoint({"result", "reviewed", "path"})
    for bad in ("limit=0", "limit=1000", "offset=-1", "status=salah", "since=2026-12-01T00:00:00"):
        assert (await admin.get(f"/v1/admin/pages?{bad}")).status_code == 422


# events

async def test_timeline_of_a_page_that_is_retried(pool, settings):
    pid = await add_page(pool)

    def process(path, profile, s, note):
        note("read", 1.2)
        return fake_envelope("yellow", reasons=["header_context.nama: rahasia Budi"])

    def broken(*a):
        raise ValueError("isi halaman Budi")

    await run_page(settings, pool, broken, pid)
    await run_page(settings, pool, process, pid)
    log = await events.for_page(pool, pid)
    assert [(e["stage"], e["level"], e["attempt"]) for e in log] == [
        ("started", "info", 1), ("retry", "warning", 1), ("started", "info", 2), ("read", "info", 2), ("done", "info", 2)]
    assert log[1]["message"].startswith("ValueError; dicoba lagi") and log[3]["duration_s"] == 1.2
    assert log[-1]["message"] == "kuning, 1 hal perlu dicek"
    assert "Budi" not in json.dumps(log)  # never page content


async def test_failed_and_timed_out_pages_are_errors(pool, settings):
    pid = await add_page(pool)
    s = dataclasses.replace(settings, page_timeout_s=0.2)
    late = []

    def slow(path, profile, s, note):
        import time
        time.sleep(0.6)
        note("read", 0.6)
        late.append(1)
        return fake_envelope()

    await run_page(s, pool, slow, pid)
    assert await wait_until(lambda: asyncio.sleep(0, bool(late)))
    log = await events.for_page(pool, pid)
    assert [(e["stage"], e["level"]) for e in log] == [("started", "info"), ("failed", "error")]

    down = await add_page(pool)
    await run_page(dataclasses.replace(settings, runtime_wait_h=0), pool, lambda *a: fake_envelope(retryable=True), down)
    last = (await events.for_page(pool, down))[-1]
    assert (last["stage"], last["message"]) == ("failed", "server inferensi tidak bisa dihubungi")


async def test_a_page_survives_when_events_cannot_be_written(pool, settings):
    pid = await add_page(pool)
    await pool.execute("DROP TABLE page_events")

    def process(path, profile, s, note):
        note("read", 1.0)
        return fake_envelope()

    assert (await run_page(settings, pool, process, pid)).result == "green"


@pytest.mark.parametrize("mode, script, stages", [
    ("pola1", {"vlm": LOGBOOK}, ["read", "validate"]),
    ("pola2", {"ocr": None, "map": LOGBOOK}, ["ocr", "map", "validate"]),
    ("pola2", {"ocr": "gagal", "vlm": LOGBOOK}, ["ocr", "read", "validate"]),
])
def test_pipeline_notes_each_step(tmp_path, mode, script, stages):
    img = tmp_path / "p.jpg"
    img.write_bytes(jpeg_bytes())
    FakeClient.calls = []
    FakeClient.script = {k: CallResult("" if v == "gagal" else "teks", v if isinstance(v, dict) else None, "stop", 2.0, 1, 1,
                                       error="output berulang: Budi" if v == "gagal" else None) for k, v in script.items()}
    seen = []
    s = dataclasses.replace(get_settings(), pipeline_mode=mode)
    pipeline.process_page(str(img), get_profile("logbook_operasional"), s, lambda *a: seen.append(a), make_reader=FakeClient)
    assert [n[0] for n in seen] == stages and all(n[1] == 2.0 for n in seen[:-1])
    if script.get("ocr") == "gagal":
        assert seen[0][2:] == ("error", "output berulang")


def test_error_kind_drops_the_detail():
    assert kind_of("InternalServerError: {'prompt': 'Siti Aminah'}") == "InternalServerError"
    assert kind_of(None) == ""


async def test_log_search(admin, pool):
    a, b = await add_page(pool), await add_page(pool, profile="catatan_kesehatan")
    await events.record(pool, a, "logbook_operasional", "started")
    await events.record(pool, a, "logbook_operasional", "failed", level="error", message="x")
    await events.record(pool, b, "catatan_kesehatan", "retry", level="warning")

    async def stages(query=""):
        return [e["stage"] for e in (await admin.get(f"/v1/admin/logs?{query}")).json()]

    assert await stages() == ["retry", "failed", "started"]
    assert await stages("level=error&level=warning") == ["retry", "failed"]
    assert await stages(f"page_id={a}") == ["failed", "started"]
    assert await stages("profile=catatan_kesehatan") == ["retry"]
    assert await stages("stage=started") == ["started"]
    newest = (await admin.get("/v1/admin/logs?limit=1")).json()[0]["id"]
    assert await stages(f"before_id={newest}") == ["failed", "started"]
    assert (await admin.get("/v1/admin/logs?level=salah")).status_code == 422


async def test_retention_purges_old_events(pool, settings):
    settings.upload_dir.mkdir(parents=True)
    for days in (91, 89):
        await events.record(pool, None, None, "queued")
        await pool.execute("UPDATE page_events SET at = now() - $1::interval WHERE id = (SELECT max(id) FROM page_events)",
                           timedelta(days=days))
    assert (await retention.run(pool, settings, dry_run=True)).events_removed == 0
    assert (await retention.run(pool, dataclasses.replace(settings, events_retention_days=None))).events_removed == 0
    assert (await retention.run(pool, settings)).events_removed == 1
    assert await pool.fetchval("SELECT count(*) FROM page_events") == 1


# overview, health, config

async def test_overview_lists_pages_in_progress(admin, pool, channel, settings):
    pid = await add_page(pool)
    await broker.publish(channel, settings.queue_name, pid, "normal")
    await pages.claim(pool, pid, False)
    o = (await admin.get("/v1/admin/overview")).json()
    assert [p["page_id"] for p in o["processing"]] == [pid] and o["processing"][0]["running_s"] >= 0
    assert o["processing"][0]["stage"] is None
    await events.record(pool, pid, "logbook_operasional", "read", duration_s=2)
    p = (await admin.get("/v1/admin/overview")).json()["processing"][0]
    assert p["stage"] == "read" and p["steps"] == ["read", "validate"]
    assert o["waiting"] == 1 and o["pages"] == {"processing": 1} and o["processing_now_allowed"] is True


@pytest.mark.parametrize("profile, mode, steps", [
    ({}, "pola1", ["read", "validate"]),
    ({}, "pola2", ["ocr", "map", "validate"]),
    ({"pipeline": "pola1", "self_consistency": True}, "pola2", ["read", "compare", "validate"]),
])
def test_steps_follow_the_pipeline(profile, mode, steps):
    assert monitor.steps_of(profile, mode) == steps


async def test_worker_reports_and_signs_off(admin, pool, channel, settings, monkeypatch):
    monkeypatch.setattr(health, "model_server", lambda *a, **k: True)
    release = []

    def process(path, profile, s, note):
        import time
        while not release:
            time.sleep(0.02)
        return fake_envelope()

    pid = await add_page(pool)
    await broker.publish(channel, settings.queue_name, pid, "normal")
    w = Worker(settings, pool, process, tick_s=0.1)
    task = start(w)

    async def busy():
        found = await events.workers(pool, 30)
        return bool(found) and found[0]["pages"] == [pid]

    assert await wait_until(busy)
    h = (await admin.get("/v1/admin/health")).json()
    assert h["workers"]["ok"] and h["postgres"]["ok"] and h["rabbitmq"]["ok"] and h["model_servers"][0]["ok"]
    assert h["disk"]["free_bytes"] > 0 and "synced" in h["clock"]
    c = (await admin.get("/v1/admin/config")).json()
    assert c["workers"][0]["config"]["vlm_model"] == settings.vlm_model
    release.append(1)
    assert await wait_until(lambda: all_finished(pool, [pid]))
    await stop(w, task)
    assert await events.workers(pool, 30) == []


async def test_silent_worker_is_offline(pool):
    await events.heartbeat(pool, "mati", [], {})
    await pool.execute("UPDATE worker_status SET seen_at = now() - interval '2 minutes'")
    assert [w["online"] for w in await events.workers(pool, 30)] == [False]


async def test_health_when_the_model_server_is_down(make_client, pool, settings):
    s = dataclasses.replace(settings, vlm_base_url="http://127.0.0.1:9/v1", ocr_base_url="http://127.0.0.1:9/v1",
                            pipeline_mode="pola2")
    c = await login(await make_client(s), pool, "kepala", "admin", ())
    h = (await c.get("/v1/admin/health")).json()
    assert [(m["name"], m["ok"]) for m in h["model_servers"]] == [("vlm", False), ("ocr", False)]
    assert h["workers"] == {"ok": False, "items": []} and h["postgres"]["ok"]


async def test_queue_that_stands_still_is_reported(pool, channel, settings, monkeypatch):
    monkeypatch.setattr(health, "model_server", lambda *a, **k: True)
    settings.upload_dir.mkdir(parents=True)

    async def queue(s=settings):
        return (await monitor.system_health(pool, channel, s))["queue"]

    assert await queue() == {"ok": True, "queued": 0, "idle_s": None}
    pid = await add_page(pool)
    assert (await queue())["ok"]
    await pool.execute("UPDATE pages SET created_at = now() - interval '20 minutes'")
    assert await queue() == {"ok": False, "queued": 1, "idle_s": 1200}
    now = datetime.now().astimezone()
    closed = f"{(now + timedelta(hours=2)):%H:%M}-{(now + timedelta(hours=3)):%H:%M}"
    assert (await queue(dataclasses.replace(settings, schedule_window=closed)))["ok"]  # waiting is planned
    other = await add_page(pool)
    await pages.claim(pool, other, False)
    assert (await queue())["ok"]  # a slow page is being read
    await pages.finish(pool, other, status="done", gate="green")
    assert (await queue())["ok"]  # one finished a moment ago
    await pool.execute("UPDATE pages SET started_at = now() - interval '1 hour', finished_at = now() - interval '1 hour' "
                       "WHERE page_id = $1", other)
    assert not (await queue())["ok"]
    await pool.execute("DELETE FROM pages WHERE page_id = $1", pid)
    assert (await queue())["ok"]  # nothing is waiting


async def test_config_shows_no_secrets(make_client, pool, settings, monkeypatch):
    monkeypatch.setenv("VLM_MODEL", "qwen")
    monkeypatch.delenv("OCR_MODEL", raising=False)
    s = dataclasses.replace(settings, vlm_base_url="http://user:sandi@model:8000/v1?key=kunci", vlm_api_key="kunci-api",
                            api_token="token-rahasia")
    c = await login(await make_client(s), pool, "kepala", "admin", ())
    r = await c.get("/v1/admin/config")
    body = r.json()["settings"]
    assert body["vlm_base_url"]["value"] == "http://model:8000/v1"
    assert body["vlm_model"]["source"] == "environment" and body["ocr_model"]["source"] == "default"
    for secret in ("sandi", "kunci", "token-rahasia", "amqp://", "postgresql://"):
        assert secret not in r.text
    assert {p["name"] for p in r.json()["profiles"]} == {"logbook_operasional", "catatan_kesehatan", "notulensi_rapat"}


def test_safe_url():
    assert safe_url("http://127.0.0.1:8000/v1") == "http://127.0.0.1:8000/v1"
    assert model_settings(get_settings()).keys() >= {"pipeline_mode", "vlm_model", "ocr_model"}


# live updates

async def next_change(q):
    return await PageFeed.next(q, 5)


async def test_feed_reports_changes_without_content(pool):
    feed = PageFeed(pool)
    q1, q2 = await feed.subscribe(), await feed.subscribe()
    pid = await add_page(pool)
    assert (await next_change(q1))["status"] == "queued" and (await next_change(q2))["page_id"] == pid
    await pages.finish(pool, pid, status="done", gate="red", review_reasons=["nama: Budi"], result={"a": "Budi"})
    change = await next_change(q1)
    assert change == {"page_id": pid, "profile": "logbook_operasional", "status": "done", "gate": "red",
                      "review_status": None, "located": False}
    await pages.set_locations(pool, pid, {"boxes": {"nama": [0, 0, 1, 1]}})
    assert await next_change(q1) == change | {"located": True}
    feed.unsubscribe(q1)
    await asyncio.gather(*feed.tasks)
    assert feed.conn is not None
    feed.unsubscribe(q2)
    await asyncio.gather(*feed.tasks)
    assert feed.conn is None and pool.get_idle_size() == pool.get_size()  # connection given back


async def test_feed_ends_streams_when_postgres_drops_it_and_recovers(pool):
    feed = PageFeed(pool)
    q = await feed.subscribe()
    pid = await feed.conn.fetchval("SELECT pg_backend_pid()")
    await pool.execute("SELECT pg_terminate_backend($1)", pid)
    assert await next_change(q) is None
    q = await feed.subscribe()
    await add_page(pool)
    assert (await next_change(q))["status"] == "queued"
    await feed.close()
    assert await next_change(q) is None


async def test_slow_browser_is_cut_off_not_the_others(pool):
    feed = PageFeed(pool)
    slow, ok = asyncio.Queue(1), await feed.subscribe()
    feed.queues.add(slow)
    await add_page(pool)
    await add_page(pool)
    assert await next_change(ok) and await next_change(ok)
    assert await next_change(slow) is None and slow not in feed.queues
    await feed.close()


async def test_stream_filters_projects_and_ends_with_the_session(pool, settings):
    await users.add_user(pool, "rina", PW, "reviewer", ["logbook_operasional"])
    token = await users.open_session(pool, "rina", 1)
    feed = PageFeed(pool)
    gen = admin_routes.changes(feed, pool, token, await users.session_user(pool, token), 13, ping_s=0.3)
    assert "event: ready" in await anext(gen)
    await done_page(pool, settings, "red", profile="catatan_kesehatan")
    mine = await done_page(pool, settings, "red")
    got = []
    while len(got) < 2:
        text = await asyncio.wait_for(anext(gen), 5)
        if text.startswith("event: page"):
            got.append(json.loads(text.split("data: ")[1]))
    assert [(g["page_id"], g["needs_review"]) for g in got] == [(mine, False), (mine, True)]
    await users.close_session(pool, token)
    with pytest.raises(StopAsyncIteration):
        for _ in range(10):
            await asyncio.wait_for(anext(gen), 5)
    await asyncio.gather(*feed.tasks)
    assert feed.conn is None


async def test_needs_review_matches_the_queue(admin, pool, settings):
    from app.services.monitor import needs_review
    below = sample_below(settings.review_sample_pct)
    ids = [await done_page(pool, settings, g) for g in ("yellow", "red")]
    ids.append(await done_page(pool, settings, "red", status="failed"))
    ids += [await done_page(pool, settings, "green", page_id=uuid_where(p), reasons=[])
            for p in (sampled, lambda u: not sampled(u))]
    ids.append(await add_page(pool))
    queue = {i["page_id"] for i in (await admin.get("/v1/review/pages")).json()["items"]}
    rows = await pages.get_pages(pool, ids)
    assert {i for i in ids if needs_review(dict(rows[i]) | {"page_id": i}, below)} == queue
    assert is_sampled(ids[3], below) and not is_sampled(ids[4], below)


async def test_stream_over_http_and_clean_shutdown(pool, channel, settings):
    """A real server: headers, an event within 5 s, and an open stream does not block the shutdown."""
    settings.upload_dir.mkdir(parents=True)
    await users.add_user(pool, "kepala", PW, "admin")
    server = uvicorn.Server(uvicorn.Config(create_app(settings, pool=pool, channel=channel), port=0, log_level="error",
                                           timeout_graceful_shutdown=1))
    task = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.05)
    port = server.servers[0].sockets[0].getsockname()[1]
    async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", timeout=10) as c:
        await c.post("/v1/review/login", json={"username": "kepala", "password": PW})

        async with c.stream("GET", "/v1/admin/stream") as r:  # a browser tab that is closed
            assert await anext(r.aiter_lines()) == "retry: 3000"

        async def connection_returned():
            return pool.get_idle_size() == pool.get_size()
        assert await wait_until(connection_returned, 5)

        async with c.stream("GET", "/v1/admin/stream") as r:
            assert r.headers["content-type"].startswith("text/event-stream") and r.headers["cache-control"] == "no-store"
            lines = r.aiter_lines()
            while await anext(lines) != "event: ready":
                pass
            pid = await add_page(pool)

            async def first_page():
                async for line in lines:
                    if line.startswith("data: ") and "page_id" in line:
                        return json.loads(line[6:])
            assert (await asyncio.wait_for(first_page(), 5))["page_id"] == pid
            server.should_exit = True
            await asyncio.wait_for(task, 10)
    assert pool.get_idle_size() == pool.get_size()
