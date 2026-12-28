"""Upload and status API (brief D.4a). It never runs a model: it stores the photo, records the page
in PostgreSQL, publishes the page ID to RabbitMQ and answers right away. The phone polls the status
when it has signal.

    uv run uvicorn app.entrypoints.api:app --host 127.0.0.1 --port 8100

Endpoints (bearer auth with API_TOKEN when it is set):
  POST /v1/pages                  multipart: file, profile, page_id (UUID made on the phone, optional)
  GET  /v1/pages/{page_id}        status record
  POST /v1/pages/status           {"page_ids": [...]}: up to 200 statuses in one round trip
  GET  /v1/pages/{page_id}/result envelope v2 once the page is done
  GET  /v1/queue                  waiting messages, pages per status, scheduled-mode window
  GET  /v1/profiles               project profiles the phone can pick
  /v1/tus                         resumable upload (tus 1.0.0), see app/entrypoints/tus.py
  GET  /healthz                   no auth; PostgreSQL and RabbitMQ reachable
  /v1/review/...                  review API with session login, see app/entrypoints/review_routes.py
  GET  /app/                      capture PWA (web/capture)
  GET  /review/                   review UI for validators (web/review)
"""

import asyncio
import hashlib
import logging
import mimetypes
import secrets
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime

import aio_pika
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from ..adapters import broker, clock
from ..adapters.db import pages
from ..adapters.db.connection import connect
from ..adapters.schema_registry import load_profiles
from ..config import ROOT, Settings, get_settings
from ..domain.jobs import in_window, next_window_start, parse_window, priority_of
from ..services import intake
from . import review_routes, tus

CHUNK = 1 << 20
WEB_DIR = ROOT / "web" / "capture"
REVIEW_DIR = ROOT / "web" / "review"
mimetypes.add_type("application/manifest+json", ".webmanifest")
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
        app.state.pool = pool or await connect(s.database_url)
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

    async def clock_status(request: Request) -> clock.ClockStatus:
        cached = getattr(request.app.state, "clock", None)
        if cached and time.monotonic() - cached[0] < 60:
            return cached[1]
        st = await asyncio.to_thread(clock.check, s.clock_max_offset_s)
        request.app.state.clock = (time.monotonic(), st)
        return st

    app.state.clock_status = clock_status

    def db(request: Request):
        return request.app.state.pool

    def mq(request: Request):
        return request.app.state.channel

    @app.get("/healthz")
    async def healthz(request: Request, pool=Depends(db), ch=Depends(mq)):
        await pool.fetchval("SELECT 1")
        await broker.waiting(ch, s.queue_name)
        # An unsynchronised clock does not stop the service; it is reported so monitoring can warn.
        return {"ok": True, "clock": (await clock_status(request)).as_dict()}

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
            view, is_new = await intake.accept(s, pool, ch, tmp, page_id=pid, profile=profiles[profile],
                                               sha256=h.hexdigest())
        except intake.UnsupportedImage as e:
            raise HTTPException(415, str(e)) from None
        finally:
            tmp.unlink(missing_ok=True)
        return JSONResponse(view | {"duplicate": not is_new}, status_code=202 if is_new else 200)

    @app.get("/v1/pages/{page_id}", dependencies=[Depends(auth)])
    async def page_status(page_id: str, pool=Depends(db)):
        rec = await pages.get_page(pool, _page_id(page_id))
        if rec is None:
            raise HTTPException(404, "halaman tidak ditemukan")
        return pages.public_view(rec)

    @app.post("/v1/pages/status", dependencies=[Depends(auth)])
    async def many_status(q: StatusQuery, pool=Depends(db)):
        ids = [_page_id(x) for x in q.page_ids]
        found = await pages.get_pages(pool, ids)
        return {pid: pages.public_view(found[pid]) if pid in found else None for pid in ids}

    @app.get("/v1/pages/{page_id}/result", dependencies=[Depends(auth)])
    async def page_result(page_id: str, pool=Depends(db)):
        rec = await pages.get_page(pool, _page_id(page_id))
        if rec is None:
            raise HTTPException(404, "halaman tidak ditemukan")
        if rec["review_status"] == "approved":
            # The model output stays as it was; the checked version is added next to it.
            return (rec["result"] or {}) | {"human_review": {
                "data": rec["reviewed"], "by": rec["reviewed_by"],
                "at": rec["reviewed_at"].isoformat(timespec="seconds"), "note": rec["review_note"]}}
        if rec["status"] != pages.DONE:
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
            "pages": await pages.count_by_status(pool),
            "worker_max_jobs": s.worker_max_jobs,
            "schedule_window": s.schedule_window or None,
            "processing_now_allowed": in_window(window, now),
            "next_window_start": nxt.isoformat(timespec="minutes") if nxt else None,
        }

    @app.get("/v1/profiles", dependencies=[Depends(auth)])
    async def profiles():
        return [{"name": name, "project_name": p["project_name"], "priority": priority_of(p)}
                for name, p in load_profiles(s.schemas_dir).items()]

    tus.add_routes(app, s, auth, db, mq)

    review_routes.add_routes(app, s, db)

    # Static apps. They hold no data; the API calls carry the token or the session cookie.
    app.mount("/app", StaticFiles(directory=WEB_DIR, html=True), name="capture")
    app.mount("/review", StaticFiles(directory=REVIEW_DIR, html=True), name="review")

    @app.get("/", include_in_schema=False)
    async def root():
        return RedirectResponse("/app/")

    return app


app = create_app()
