"""Upload and status API (brief D.4a). It never runs a model: it stores the photo, records the page
in PostgreSQL, publishes the page ID to RabbitMQ and answers right away. The phone polls the status
when it has signal.

    uv run uvicorn app.api:app --host 127.0.0.1 --port 8100

Endpoints (bearer auth with API_TOKEN when it is set):
  POST /v1/pages                  multipart: file, profile, page_id (UUID made on the phone, optional)
  GET  /v1/pages/{page_id}        status record
  POST /v1/pages/status           {"page_ids": [...]}: up to 200 statuses in one round trip
  GET  /v1/pages/{page_id}/result envelope v2 once the page is done
  GET  /v1/queue                  waiting messages, pages per status, scheduled-mode window
  GET  /healthz                   no auth; PostgreSQL and RabbitMQ reachable

Until resumable upload (tus) is in front of this, a lost upload is sent again with the same page_id.
"""

import hashlib
import logging
import os
import secrets
import uuid
from contextlib import asynccontextmanager
from datetime import datetime

import aio_pika
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse
from PIL import Image, UnidentifiedImageError
from pillow_heif import register_heif_opener
from pydantic import BaseModel, Field

from . import broker, store
from .config import Settings, get_settings
from .jobs import in_window, next_window_start, parse_window, priority_of
from .schema_registry import load_profiles

register_heif_opener()
ALLOWED_FORMATS = {"JPEG": "jpg", "PNG": "png", "HEIF": "heic", "WEBP": "webp"}
CHUNK = 1 << 20
log = logging.getLogger("ocr.api")


class StatusQuery(BaseModel):
    page_ids: list[str] = Field(max_length=200)


def _page_id(value: str) -> str:
    try:
        return str(uuid.UUID(value))
    except (ValueError, AttributeError, TypeError):
        raise HTTPException(422, "page_id harus UUID") from None


def create_app(settings: Settings | None = None, pool=None, channel=None) -> FastAPI:
    """pool and channel can be injected (tests); otherwise they are opened in the lifespan."""
    s = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        s.upload_dir.mkdir(parents=True, exist_ok=True)
        conn = None
        app.state.pool = pool or await store.connect(s.database_url)
        if channel is None:
            conn = await aio_pika.connect_robust(s.amqp_url)
            app.state.channel = await conn.channel(publisher_confirms=True)
        else:
            app.state.channel = channel
        await broker.declare(app.state.channel, s.queue_name, s.retry_steps_s)
        yield
        if conn is not None:
            await conn.close()
        if pool is None:
            await app.state.pool.close()

    app = FastAPI(title="OCR tulisan tangan", version="0.2.0", lifespan=lifespan)

    def auth(request: Request) -> None:
        if not s.api_token:
            return
        given = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
        if not secrets.compare_digest(given.encode(), s.api_token.encode()):
            raise HTTPException(401, "token tidak valid")

    def db(request: Request):
        return request.app.state.pool

    def mq(request: Request):
        return request.app.state.channel

    @app.get("/healthz")
    async def healthz(pool=Depends(db), ch=Depends(mq)):
        await pool.fetchval("SELECT 1")
        await broker.waiting(ch, s.queue_name)
        return {"ok": True}

    @app.post("/v1/pages", dependencies=[Depends(auth)])
    async def upload_page(file: UploadFile = File(...), profile: str = Form(...), page_id: str | None = Form(None),
                          pool=Depends(db), ch=Depends(mq)):
        profiles = load_profiles(s.schemas_dir)
        if profile not in profiles:
            raise HTTPException(422, f"profil tidak dikenal: {profile}. Tersedia: {sorted(profiles)}")
        pid = _page_id(page_id) if page_id else str(uuid.uuid4())

        # Stream to a temp file with a size cap, hashing as we go. The client filename is never used.
        limit = int(s.max_upload_mb * CHUNK)
        tmp = s.upload_dir / f".tmp-{uuid.uuid4().hex}"
        h, size = hashlib.sha256(), 0
        try:
            with open(tmp, "wb") as out:
                while chunk := await file.read(CHUNK):
                    size += len(chunk)
                    if size > limit:
                        raise HTTPException(413, f"file lebih dari {s.max_upload_mb:g} MB")
                    h.update(chunk)
                    out.write(chunk)
            try:
                with Image.open(tmp) as img:
                    fmt = img.format
                    img.verify()
            except (UnidentifiedImageError, OSError, SyntaxError):
                raise HTTPException(415, "file bukan gambar yang bisa dibaca") from None
            if fmt not in ALLOWED_FORMATS:
                raise HTTPException(415, f"format {fmt} tidak didukung; pakai JPEG, PNG, HEIC, atau WEBP")

            final = s.upload_dir / f"{pid}.{ALLOWED_FORMATS[fmt]}"
            prio = priority_of(profiles[profile])
            reported, is_new = await store.insert_page(pool, page_id=pid, profile=profile, priority=prio,
                                                       sha256=h.hexdigest(), path=str(final))
            if not is_new:
                existing = await store.get_page(pool, reported)
                return JSONResponse(store.public_view(existing) | {"duplicate": True}, status_code=200)
            try:
                os.replace(tmp, final)
            except OSError:
                await store.delete_page(pool, pid)
                raise
        finally:
            tmp.unlink(missing_ok=True)

        # The page is stored; if publishing fails the worker's sweep publishes it later.
        try:
            await broker.publish(ch, s.queue_name, pid, prio)
            await store.mark_enqueued(pool, pid)
        except Exception:
            log.exception("publish failed for %s; left for the worker sweep", pid)
        rec = await store.get_page(pool, pid)
        return JSONResponse(store.public_view(rec) | {"duplicate": False}, status_code=202)

    @app.get("/v1/pages/{page_id}", dependencies=[Depends(auth)])
    async def page_status(page_id: str, pool=Depends(db)):
        rec = await store.get_page(pool, _page_id(page_id))
        if rec is None:
            raise HTTPException(404, "halaman tidak ditemukan")
        return store.public_view(rec)

    @app.post("/v1/pages/status", dependencies=[Depends(auth)])
    async def many_status(q: StatusQuery, pool=Depends(db)):
        ids = [_page_id(x) for x in q.page_ids]
        found = await store.get_pages(pool, ids)
        return {pid: store.public_view(found[pid]) if pid in found else None for pid in ids}

    @app.get("/v1/pages/{page_id}/result", dependencies=[Depends(auth)])
    async def page_result(page_id: str, pool=Depends(db)):
        rec = await store.get_page(pool, _page_id(page_id))
        if rec is None:
            raise HTTPException(404, "halaman tidak ditemukan")
        if rec["status"] != store.DONE:
            raise HTTPException(409, f"belum selesai (status: {rec['status']})")
        if rec["result"] is None:  # timed out: done/red with no model output
            raise HTTPException(404, f"tidak ada hasil model: {rec['error'] or 'lihat status'}")
        return rec["result"]

    @app.get("/v1/queue", dependencies=[Depends(auth)])
    async def queue(pool=Depends(db), ch=Depends(mq)):
        window = parse_window(s.schedule_window)
        now = datetime.now().astimezone()
        nxt = next_window_start(window, now)
        return {
            "waiting": await broker.waiting(ch, s.queue_name),
            "pages": await store.count_by_status(pool),
            "worker_max_jobs": s.worker_max_jobs,
            "schedule_window": s.schedule_window or None,
            "processing_now_allowed": in_window(window, now),
            "next_window_start": nxt.isoformat(timespec="minutes") if nxt else None,
        }

    return app


app = create_app()
