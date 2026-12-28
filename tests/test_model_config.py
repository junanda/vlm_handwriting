"""Model settings from the dashboard: which apply, who may change them, trials, and the servers allowed."""

import asyncio
import dataclasses
import json
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import asyncpg
import pytest

from app.adapters import broker, health
from app.adapters.db import audit, events, pages
from app.adapters.db import model_config as store
from app.config import get_settings
from app.entrypoints.worker import Worker, run_config_test, run_page
from app.services import model_config, retention

from .conftest import add_page, fake_envelope
from .test_admin import login
from .test_worker import all_finished, start, stop, wait_until

HOME, OTHER = "http://127.0.0.1:9/v1", "http://127.0.0.1:19/v1"
OFFERED = {HOME: ["ocr-a", "vlm-a", "vlm-b"], OTHER: ["ocr-a", "vlm-c"]}


@pytest.fixture
def s(settings, monkeypatch):
    monkeypatch.setattr(health, "list_models", lambda url, *a, **k: OFFERED.get(url.replace("user:sandi@", "").rstrip("/")))
    return dataclasses.replace(settings, vlm_base_url=HOME, ocr_base_url=HOME, vlm_model="vlm-a", ocr_model="ocr-a",
                               pipeline_mode="pola1", model_servers=("http://user:sandi@127.0.0.1:19/v1/",))


@pytest.fixture
async def admin(make_client, pool, s):
    return await login(await make_client(s), pool, "kepala", "admin", ())


def values(s, **changes):
    return model_config.values_of(s) | changes


async def save(client, base, **body):
    return await client.put("/v1/admin/config", json={"base_version": base} | body)


async def worker_online(pool, version=0):
    await events.heartbeat(pool, "w1", [], {"config_version": version})


# changing

async def test_change_applies_to_the_next_page_and_is_recorded(admin, pool, s):
    seen = []

    def process(path, profile, settings, note):
        seen.append((settings.vlm_model, settings.pipeline_mode, settings.img_max_side))
        return fake_envelope()

    a, b = await add_page(pool), await add_page(pool)
    await run_page(s, pool, process, a)
    r = await save(admin, 0, settings=values(s, vlm_model="vlm-b", pipeline_mode="pola2", img_max_side=1200))
    assert r.status_code == 200, r.text
    c = r.json()
    assert c["version"] == c["latest"] == 1 and c["settings"]["vlm_model"] | {"env": ""} == {
        "value": "vlm-b", "env": "", "source": "dashboard"}
    assert c["settings"]["page_timeout_s"]["source"] != "dashboard"
    assert c["history"][0]["by"] == "kepala" and c["history"][0]["changes"] == {
        "vlm_model": ["vlm-a", "vlm-b"], "pipeline_mode": ["pola1", "pola2"], "img_max_side": [s.img_max_side, 1200]}
    assert {p["pipeline"] for p in c["profiles"]} == {"pola2"}
    await run_page(s, pool, process, b)
    assert seen == [("vlm-a", "pola1", s.img_max_side), ("vlm-b", "pola2", 1200)]
    assert [(await pages.get_page(pool, p))["config_version"] for p in (a, b)] == [0, 1]
    assert (await admin.get(f"/v1/review/pages/{b}")).json()["page"]["config_version"] == 1
    entry = await pool.fetchrow("SELECT * FROM audit_log WHERE action = 'config_change'")
    assert entry["actor"] == "kepala" and entry["detail"]["version"] == 1
    assert (await audit.verify(pool))[0]


async def test_page_being_read_keeps_its_settings(admin, pool, s):
    reading, go = threading.Event(), threading.Event()

    def process(path, profile, settings, note):
        reading.set()
        go.wait(10)
        return fake_envelope() | {"model": settings.vlm_model}

    pid = await add_page(pool)
    task = asyncio.create_task(run_page(s, pool, process, pid))
    await asyncio.to_thread(reading.wait, 10)
    assert (await save(admin, 0, settings=values(s, vlm_model="vlm-b"))).status_code == 200
    go.set()
    await task
    rec = await pages.get_page(pool, pid)
    assert rec["config_version"] == 0 and rec["result"]["model"] == "vlm-a"


async def test_restore_an_earlier_version_and_the_environment(admin, pool, s):
    await save(admin, 0, settings=values(s, vlm_model="vlm-b"))
    await save(admin, 1, settings=values(s, img_max_side=1000))
    c = (await save(admin, 2, restore=1)).json()
    assert c["version"] == 3 and c["settings"]["vlm_model"]["value"] == "vlm-b"
    assert c["settings"]["img_max_side"]["value"] == s.img_max_side and c["history"][0]["restored_from"] == 1
    c = (await save(admin, 3, restore=0)).json()
    assert c["version"] == 4 and c["history"][0]["environment"] and c["settings"]["vlm_model"]["value"] == "vlm-a"
    assert c["settings"]["vlm_model"]["source"] != "dashboard"
    # Following the environment means its later changes apply too.
    assert (await model_config.effective(pool, dataclasses.replace(s, vlm_model="baru"))).settings.vlm_model == "baru"
    assert (await save(admin, 4, restore=0)).status_code == 422  # nothing changes
    assert (await save(admin, 4, restore=99)).status_code == 422


async def test_two_admins_do_not_overwrite_each_other(admin, pool, s):
    both = await asyncio.gather(save(admin, 0, settings=values(s, vlm_model="vlm-b")),
                                save(admin, 0, settings=values(s, img_max_side=1000)))
    assert sorted(r.status_code for r in both) == [200, 409]
    assert "kepala" in (await save(admin, 0, settings=values(s, img_max_side=900))).json()["detail"]
    assert await pool.fetchval("SELECT count(*) FROM model_config") == 1


@pytest.mark.parametrize("change", [
    {"vlm_base_url": "http://jahat.example/v1"}, {"vlm_model": "tidak-ada"}, {"vlm_base_url": OTHER},  # vlm-a is not there
    {"pipeline_mode": "pola3"}, {"img_max_side": 100}, {"ocr_word_conf": 2}, {"vlm_api_key": "x"}, {},
])
async def test_refused_values(admin, pool, s, change):
    assert (await save(admin, 0, settings=values(s, **change))).status_code == 422
    pid = await add_page(pool)
    await worker_online(pool)
    if change:
        r = await admin.post("/v1/admin/config/test", json={"page_id": pid, "settings": values(s, **change)})
        assert r.status_code == 422
    assert await store.latest(pool) is None and not await store.test_waiting(pool)


async def test_history_cannot_be_rewritten(admin, pool, s):
    await save(admin, 0, settings=values(s, vlm_model="vlm-b"))
    for sql in ("UPDATE model_config SET created_by = 'x'", "DELETE FROM model_config"):
        with pytest.raises(asyncpg.RaiseError):
            await pool.execute(sql)


async def test_only_admins_and_only_json(make_client, pool, s):
    c = await login(await make_client(s), pool)
    body = {"base_version": 0, "restore": 0}
    assert (await c.put("/v1/admin/config", json=body)).status_code == 403
    assert (await c.get("/v1/admin/config/servers")).status_code == 403
    assert (await c.post("/v1/admin/config/test", json={"page_id": str(uuid.uuid4()), "settings": values(s)})).status_code == 403
    assert (await c.get(f"/v1/admin/config/test/{uuid.uuid4()}")).status_code == 403
    await login(c, pool, "kepala", "admin", ())
    r = await c.put("/v1/admin/config", content=json.dumps(body), headers={"Content-Type": "text/plain"})
    assert r.status_code == 415


# servers

async def test_server_list_hides_passwords_and_the_call_keeps_them(admin, pool, s):
    r = await admin.get("/v1/admin/config/servers")
    assert r.json() == [{"url": HOME, "models": OFFERED[HOME]}, {"url": OTHER, "models": OFFERED[OTHER]}]
    r = await save(admin, 0, settings=values(s, vlm_base_url=OTHER, vlm_model="vlm-c"))
    assert r.status_code == 200 and "sandi" not in r.text
    assert (await model_config.effective(pool, s)).settings.vlm_base_url == "http://user:sandi@127.0.0.1:19/v1/"
    assert "sandi" not in json.dumps([dict(x) for x in await pool.fetch("SELECT settings, changes FROM model_config")])


async def test_server_taken_off_the_list_is_never_used(admin, make_client, pool, s):
    await save(admin, 0, settings=values(s, vlm_base_url=OTHER, vlm_model="vlm-c"))
    less = dataclasses.replace(s, model_servers=())
    now = await model_config.effective(pool, less)
    assert now.settings == less and now.version == 0 and OTHER in now.problem
    c = await make_client(less)
    c.cookies = admin.cookies
    body = (await c.get("/v1/admin/config")).json()
    assert body["version"] == 0 and body["latest"] == 1 and "Versi 1 tidak dipakai" in body["problem"]
    assert (await save(c, 1, restore=1)).status_code == 422
    assert (await save(c, 1, restore=0)).json()["problem"] is None  # the way out


async def test_restore_works_while_an_unrelated_server_is_down(admin, pool, s, monkeypatch):
    await save(admin, 0, settings=values(s, img_max_side=1000))
    monkeypatch.setattr(health, "list_models", lambda *a, **k: None)
    assert (await save(admin, 1, settings=values(s, img_max_side=1100))).status_code == 200
    r = await save(admin, 2, settings=values(s, vlm_model="vlm-b"))
    assert r.status_code == 422 and "tidak menjawab" in r.json()["detail"]
    assert (await save(admin, 2, restore=0)).status_code == 200


def test_list_models_reads_the_runtime_answer():
    asked = []

    class Answer(BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.headers["Authorization"])
            self.send_response(200)
            self.end_headers()
            self.wfile.write({"/v1/models": b'{"data": [{"id": "b"}, {"id": "a"}]}'}.get(self.path, b"<html>"))

        def log_message(self, *a):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Answer)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        assert health.list_models(f"{base}/v1", "k") == ["a", "b"]
        assert health.list_models(base, "k") is None
        with_login = f"{base}/v1/".replace("//", "//user:s%40ndi@", 1)
        assert health.list_models(with_login, "k") == ["a", "b"] and health.model_server(with_login, "k")
        assert asked[0] == "Bearer k" and asked[2] == asked[3] == "Basic dXNlcjpzQG5kaQ=="
    finally:
        server.shutdown()
        server.server_close()
    assert health.list_models(f"{base}/v1", "k") is None


def test_model_servers_setting(monkeypatch):
    monkeypatch.setenv("MODEL_SERVERS", " http://a/v1, ,http://b/v1 ")
    assert get_settings().model_servers == ("http://a/v1", "http://b/v1")


# trials

def trial_envelope(path, profile, settings, note):
    return fake_envelope("yellow", reasons=["extracted_records.0.jam: ragu"]) | {
        "model": settings.vlm_model, "extracted_records": [{"jam": "07:00"}], "header_context": {"tanggal": "2026-03-02"}}


async def test_trial_runs_in_the_worker_and_leaves_the_page_alone(admin, pool, channel, s):
    pid = await add_page(pool)
    await pages.finish(pool, pid, status="done", gate="green", result=fake_envelope())
    before = dict(await pages.get_page(pool, pid))
    seen = []

    def process(path, profile, settings, note):
        seen.append(settings.vlm_model)
        note("read", 1.0)
        return trial_envelope(path, profile, settings, note)

    closed = dataclasses.replace(s, schedule_window="00:00-00:00")  # outside the schedule
    w = Worker(closed, pool, process, tick_s=0.1)
    task = start(w)
    try:
        async def reported():
            return bool(await events.workers(pool, 30))
        assert await wait_until(reported)
        r = await admin.post("/v1/admin/config/test", json={"page_id": pid, "settings": values(s, vlm_model="vlm-b")})
        assert r.status_code == 202, r.text
        url = f"/v1/admin/config/test/{r.json()['test_id']}"

        async def finished():
            return (await admin.get(url)).json()["status"] == "done"
        assert await wait_until(finished)
    finally:
        await stop(w, task)
    t = (await admin.get(url)).json()
    assert seen == ["vlm-b"] and t["result"]["gate"] == "yellow" and t["result"]["latency_s"] == 1.5
    assert t["result"]["data"]["extracted_records"] == [{"jam": "07:00"}]
    assert t["result"]["issues"] == [{"path": "extracted_records[0].jam", "message": "ragu"}]
    assert dict(await pages.get_page(pool, pid)) == before and await events.for_page(pool, pid) == []
    assert await store.latest(pool) is None
    assert [e["action"] for e in await audit.for_page(pool, pid)] == ["config_test"]


async def test_trial_and_pages_share_the_slots(admin, pool, channel, s):
    running, most, lock = 0, 0, threading.Lock()

    def process(path, profile, settings, note):
        nonlocal running, most
        import time
        with lock:
            running += 1
            most = max(most, running)
        time.sleep(0.3)
        with lock:
            running -= 1
        return fake_envelope()

    ids = [await add_page(pool) for _ in range(6)]
    for i in ids:
        await broker.publish(channel, s.queue_name, i, "normal")
    test_id = await store.add_test(pool, page_id=ids[0], settings=values(s), username="kepala")
    w = Worker(s, pool, process, tick_s=0.1)
    task = start(w)

    async def tested():
        return (await store.get_test(pool, test_id))["status"] == "done"
    assert await wait_until(tested)
    assert not await all_finished(pool, ids)  # a full queue does not hold the trial back
    assert await wait_until(lambda: all_finished(pool, ids))
    await stop(w, task)
    assert most == 1


async def test_trial_needs_a_worker_a_photo_and_its_turn(admin, pool, s):
    pid, gone = await add_page(pool), await add_page(pool)

    async def ask(page=pid):
        r = await admin.post("/v1/admin/config/test", json={"page_id": page, "settings": values(s, vlm_model="vlm-b")})
        return r.status_code, r.json().get("detail", "")

    assert (await ask())[0] == 409
    await events.heartbeat(pool, "lama", [], {})  # a worker from before this feature would never answer
    assert (await ask())[0] == 409
    await worker_online(pool)
    assert (await ask(str(uuid.uuid4())))[0] == 404
    await pages.record_photo_deleted(pool, gone, actor="t", detail={})
    assert "sudah dihapus" in (await ask(gone))[1]
    assert (await ask())[0] == 202
    assert (await ask()) == (409, "uji lain masih berjalan; tunggu sampai selesai")
    await pool.execute("UPDATE config_tests SET created_at = now() - interval '1 hour'")
    assert not await store.test_waiting(pool)
    assert (await ask())[0] == 202  # the forgotten one no longer blocks
    old = await pool.fetchrow("SELECT * FROM config_tests WHERE status = 'failed'")
    assert "tidak ada worker" in old["error"]


async def test_failed_trials_say_why(pool, s):
    pid = await add_page(pool)

    async def outcome(process, settings=s, chosen=None):
        test_id = await store.add_test(pool, page_id=pid, settings=chosen or values(s), username="k")
        await run_config_test(settings, pool, process, await store.claim_test(pool))
        t = await store.get_test(pool, test_id)
        assert t["status"] == "failed" and t["result"] is None
        return t["error"]

    def broken(*a):
        raise OSError("isi halaman rahasia")

    def slow(*a):
        import time
        time.sleep(0.5)

    assert await outcome(broken) == "halaman tidak bisa dibaca (OSError)"
    assert "tidak bisa dihubungi" in await outcome(lambda *a: fake_envelope(retryable=True))
    assert "batas waktu" in await outcome(slow, dataclasses.replace(s, page_timeout_s=0.1))
    called = []
    assert "tidak ada di daftar" in await outcome(lambda *a: called.append(1), chosen=values(s, vlm_base_url="http://jahat/v1"))
    assert called == []


async def test_old_trials_are_purged(pool, s):
    s.upload_dir.mkdir(parents=True)
    test_id = await store.add_test(pool, page_id=str(uuid.uuid4()), settings={}, username="k")
    await retention.run(pool, s)
    assert await store.get_test(pool, test_id)
    await pool.execute("UPDATE config_tests SET created_at = now() - interval '8 days'")
    await retention.run(pool, s, dry_run=True)
    assert await store.get_test(pool, test_id)
    await retention.run(pool, s)
    assert await store.get_test(pool, test_id) is None
