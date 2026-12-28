import base64
import dataclasses
import time
import uuid

import pytest

from app.adapters import broker
from app.adapters.db import pages

from .conftest import jpeg_bytes

TUS = {"Tus-Resumable": "1.0.0"}
PATCH = TUS | {"Content-Type": "application/offset+octet-stream"}


def meta(profile="logbook_operasional", page_id=None) -> str:
    pairs = {"profile": profile} | ({"page_id": page_id} if page_id else {})
    return ",".join(f"{k} {base64.b64encode(v.encode()).decode()}" for k, v in pairs.items())


async def create(client, data: bytes, page_id=None, profile="logbook_operasional", **headers):
    return await client.post("/v1/tus", headers=TUS | {
        "Upload-Length": str(len(data)), "Upload-Metadata": meta(profile, page_id)} | headers)


async def send(client, url, data: bytes, offset: int):
    return await client.patch(url, content=data, headers=PATCH | {"Upload-Offset": str(offset)})


async def test_options_advertises_tus(client):
    r = await client.options("/v1/tus")
    assert r.status_code == 204
    assert r.headers["tus-version"] == "1.0.0" and "creation" in r.headers["tus-extension"]


async def test_upload_in_chunks_with_resume(client, pool, channel, settings):
    data, pid = jpeg_bytes(), str(uuid.uuid4())
    r = await create(client, data, pid)
    assert r.status_code == 201 and r.headers["location"] == f"/v1/tus/{pid}"
    url = r.headers["location"]

    half = len(data) // 2
    r = await send(client, url, data[:half], 0)
    assert r.status_code == 204 and r.headers["upload-offset"] == str(half)
    assert "x-page-id" not in r.headers
    assert await pages.get_page(pool, pid) is None

    # Connection dropped here; the phone asks where to continue.
    r = await client.head(url, headers=TUS)
    assert r.headers["upload-offset"] == str(half) and r.headers["upload-length"] == str(len(data))

    r = await send(client, url, data[half:], half)
    assert r.status_code == 204 and r.headers["x-page-id"] == pid and r.headers["x-page-duplicate"] == "0"
    rec = await pages.get_page(pool, pid)
    assert rec["status"] == "queued" and rec["enqueued_at"] is not None
    assert (settings.upload_dir / f"{pid}.jpg").read_bytes() == data
    assert await broker.waiting(channel, settings.queue_name) == 1
    assert not list((settings.upload_dir / ".tus").glob("*.part"))


async def test_lost_final_reply_is_answered_by_head_and_create(client, channel, settings):
    data, pid = jpeg_bytes(), str(uuid.uuid4())
    url = (await create(client, data, pid)).headers["location"]
    await send(client, url, data, 0)

    r = await client.head(url, headers=TUS)
    assert r.headers["upload-offset"] == str(len(data)) and r.headers["x-page-id"] == pid
    r = await create(client, data, pid)
    assert r.status_code == 201 and r.headers["x-page-id"] == pid
    r = await send(client, url, b"", len(data))
    assert r.status_code == 204 and r.headers["x-page-id"] == pid
    assert await broker.waiting(channel, settings.queue_name) == 1


async def test_wrong_offset_is_409_with_the_real_one(client):
    data = jpeg_bytes()
    url = (await create(client, data)).headers["location"]
    await send(client, url, data[:100], 0)
    r = await send(client, url, data[100:], 50)
    assert r.status_code == 409 and r.headers["upload-offset"] == "100"


async def test_more_bytes_than_announced_is_rejected(client):
    data = jpeg_bytes()
    url = (await create(client, data)).headers["location"]
    r = await send(client, url, data + b"extra", 0)
    assert r.status_code == 413
    assert (await client.head(url, headers=TUS)).headers["upload-offset"] == "0"


async def test_same_photo_under_new_page_id_points_to_first(client, channel, settings):
    data = jpeg_bytes()
    first = (await client.post("/v1/pages", data={"profile": "logbook_operasional"},
                               files={"file": ("a.jpg", data, "image/jpeg")})).json()["page_id"]
    url = (await create(client, data, str(uuid.uuid4()))).headers["location"]
    r = await send(client, url, data, 0)
    assert r.headers["x-page-id"] == first and r.headers["x-page-duplicate"] == "1"
    assert await broker.waiting(channel, settings.queue_name) == 1
    assert len(list(settings.upload_dir.glob("*.jpg"))) == 1


async def test_not_an_image_is_415_and_cleaned_up(client, pool, settings):
    data, pid = b"%PDF-1.4 bukan foto", str(uuid.uuid4())
    url = (await create(client, data, pid)).headers["location"]
    r = await send(client, url, data, 0)
    assert r.status_code == 415
    assert await pages.get_page(pool, pid) is None
    assert not list((settings.upload_dir / ".tus").iterdir())
    assert (await client.head(url, headers=TUS)).status_code == 404


@pytest.mark.parametrize("headers, code", [
    ({"Upload-Length": "10", "Upload-Metadata": meta("tidak_ada")}, 422),
    ({"Upload-Length": "10", "Upload-Metadata": meta(page_id="bukan-uuid")}, 422),
    ({"Upload-Length": "10", "Upload-Metadata": "profile !!!"}, 400),
    ({"Upload-Metadata": meta()}, 400),
    ({"Upload-Length": str(30 << 20), "Upload-Metadata": meta()}, 413),
])
async def test_bad_create(client, headers, code):
    assert (await client.post("/v1/tus", headers=TUS | headers)).status_code == code


async def test_same_page_id_for_another_file_is_409(client):
    pid = str(uuid.uuid4())
    await create(client, jpeg_bytes(), pid)
    assert (await create(client, jpeg_bytes(40) + b"x", pid)).status_code == 409


async def test_version_header_and_token_required(make_client, settings):
    c = await make_client(dataclasses.replace(settings, api_token="rahasia-panjang"))
    data = jpeg_bytes()
    r = await c.post("/v1/tus", headers={"Upload-Length": str(len(data)), "Upload-Metadata": meta()})
    assert r.status_code == 412
    assert (await create(c, data)).status_code == 401
    assert (await create(c, data, Authorization="Bearer rahasia-panjang")).status_code == 201
    assert (await c.options("/v1/tus")).status_code == 204


async def test_delete_drops_unfinished_upload(client, settings):
    data = jpeg_bytes()
    url = (await create(client, data)).headers["location"]
    await send(client, url, data[:10], 0)
    assert (await client.delete(url, headers=TUS)).status_code == 204
    assert (await client.head(url, headers=TUS)).status_code == 404
    assert not list((settings.upload_dir / ".tus").iterdir())


async def test_old_unfinished_uploads_expire(make_client, settings):
    c = await make_client(dataclasses.replace(settings, tus_expire_h=0.0001))
    data = jpeg_bytes()
    url = (await create(c, data)).headers["location"]
    await send(c, url, data[:10], 0)
    time.sleep(0.5)
    await create(c, jpeg_bytes(40))
    assert (await c.head(url, headers=TUS)).status_code == 404


async def test_profiles_and_capture_app_are_served(client):
    names = {p["name"]: p["priority"] for p in (await client.get("/v1/profiles")).json()}
    assert names["catatan_kesehatan"] == "high" and names["logbook_operasional"] == "normal"
    r = await client.get("/app/")
    assert r.status_code == 200 and "Foto Halaman" in r.text
    assert (await client.get("/app/sw.js")).status_code == 200
    assert (await client.get("/app/manifest.webmanifest")).headers["content-type"].startswith("application/manifest+json")
    assert (await client.get("/", follow_redirects=False)).headers["location"] == "/app/"
