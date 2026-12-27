import dataclasses
import uuid

import httpx
import pytest

from app import broker, store
from app.api import create_app

from .conftest import jpeg_bytes


@pytest.fixture
def make_client(pool, channel):
    async def make(s):
        s.upload_dir.mkdir(parents=True, exist_ok=True)
        app = create_app(s, pool=pool, channel=channel)
        app.state.pool, app.state.channel = pool, channel  # ASGITransport skips the lifespan
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")

    return make


@pytest.fixture
async def client(make_client, settings):
    return await make_client(settings)


def form(profile="logbook_operasional", page_id=None, data=None, name="foto.jpg"):
    fields = {"profile": profile} | ({"page_id": page_id} if page_id else {})
    return {"data": fields, "files": {"file": (name, data if data is not None else jpeg_bytes(), "image/jpeg")}}


async def test_upload_is_stored_and_published(client, pool, channel, settings):
    pid = str(uuid.uuid4())
    r = await client.post("/v1/pages", **form(page_id=pid))
    assert r.status_code == 202
    body = r.json()
    assert body["page_id"] == pid and body["status"] == "queued" and body["priority"] == "normal"
    assert (settings.upload_dir / f"{pid}.jpg").exists()
    assert not list(settings.upload_dir.glob(".tmp-*"))
    assert (await store.get_page(pool, pid))["enqueued_at"] is not None
    assert await broker.waiting(channel, settings.queue_name) == 1


async def test_retry_with_same_page_id_is_not_a_new_job(client, channel, settings):
    pid = str(uuid.uuid4())
    await client.post("/v1/pages", **form(page_id=pid))
    r = await client.post("/v1/pages", **form(page_id=pid))
    assert r.status_code == 200 and r.json()["duplicate"] and r.json()["page_id"] == pid
    assert await broker.waiting(channel, settings.queue_name) == 1


async def test_same_photo_twice_points_to_first_page(client, channel, settings):
    first = (await client.post("/v1/pages", **form())).json()["page_id"]
    r = await client.post("/v1/pages", **form(page_id=str(uuid.uuid4())))
    assert r.status_code == 200 and r.json()["page_id"] == first
    assert await broker.waiting(channel, settings.queue_name) == 1
    assert len(list(settings.upload_dir.iterdir())) == 1


async def test_health_profile_is_high_priority(client):
    r = await client.post("/v1/pages", **form(profile="catatan_kesehatan"))
    assert r.json()["priority"] == "high"


@pytest.mark.parametrize("kwargs, code", [
    ({"profile": "tidak_ada"}, 422),
    ({"page_id": "../../etc/passwd"}, 422),
    ({"data": b"%PDF-1.4 bukan foto", "name": "x.pdf"}, 415),
])
async def test_bad_uploads_are_rejected(client, settings, kwargs, code):
    r = await client.post("/v1/pages", **form(**kwargs))
    assert r.status_code == code
    assert not list(settings.upload_dir.iterdir())


async def test_too_large_upload(make_client, settings):
    c = await make_client(dataclasses.replace(settings, max_upload_mb=0.0001))
    assert (await c.post("/v1/pages", **form())).status_code == 413
    assert not list(settings.upload_dir.iterdir())


async def test_token_required_when_set(make_client, settings):
    c = await make_client(dataclasses.replace(settings, api_token="rahasia-panjang"))
    assert (await c.post("/v1/pages", **form())).status_code == 401
    assert (await c.get("/v1/queue")).status_code == 401
    r = await c.post("/v1/pages", **form(), headers={"Authorization": "Bearer rahasia-panjang"})
    assert r.status_code == 202
    assert (await c.get("/healthz")).status_code == 200


async def test_status_and_result_flow(client, pool):
    pid = (await client.post("/v1/pages", **form())).json()["page_id"]
    other = str(uuid.uuid4())
    r = await client.post("/v1/pages/status", json={"page_ids": [pid, other]})
    assert r.json()[pid]["status"] == "queued" and r.json()[other] is None
    assert (await client.get(f"/v1/pages/{pid}/result")).status_code == 409

    await store.finish(pool, pid, status="done", gate="green", result={"ok": 1})
    assert (await client.get(f"/v1/pages/{pid}")).json()["gate"] == "green"
    assert (await client.get(f"/v1/pages/{pid}/result")).json() == {"ok": 1}
    assert (await client.get(f"/v1/pages/{uuid.uuid4()}")).status_code == 404


async def test_queue_stats_follow_the_queue(client):
    assert (await client.get("/v1/queue")).json()["waiting"] == 0
    await client.post("/v1/pages", **form())
    await client.post("/v1/pages", **form(data=jpeg_bytes(30)))
    q = (await client.get("/v1/queue")).json()
    assert q["waiting"] == 2 and q["pages"] == {"queued": 2} and q["processing_now_allowed"]
