"""Dashboard API (docs/prd-dashboard.md). Uses the review login; reviewers only see their own projects.

    POST /v1/admin/pages              multipart: file, profile. Needs the header X-Requested-With: dashboard
    GET  /v1/admin/pages              ?profile=&status=&gate=&review=none|approved|rephoto&since=&until=&page_id=
                                      &limit=&offset=
    GET  /v1/admin/pages/{id}/events  timeline of one page
    GET  /v1/admin/overview           counts, pages in progress, queue
    GET  /v1/admin/stream             Server-Sent Events: page changes
  Admins only:
    GET  /v1/admin/health             PostgreSQL, RabbitMQ, model servers, workers, disk, clock
    GET  /v1/admin/logs               ?page_id=&profile=&stage=&level=&since=&until=&before_id=&limit=
    GET  /v1/admin/config             model settings in effect and where they come from

One page with its data and photo comes from /v1/review/pages/{id}, which also logs the view.
"""

import json
import time
import uuid
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import AwareDatetime

from ..adapters.db import audit, events, pages, users
from ..adapters.db.feed import PageFeed
from ..adapters.schema_registry import load_profiles
from ..config import Settings
from ..domain.events import LEVELS, STAGES
from ..domain.sampling import sample_below
from ..services import monitor, review
from . import session, upload

PING_S = 15
HEALTH_CACHE_S = 10


def add_routes(app: FastAPI, s: Settings, db, mq) -> None:
    current_user = session.current_user(db)
    admin = session.admin_only(current_user)
    below = sample_below(s.review_sample_pct)

    def feed_of(request: Request, pool) -> PageFeed:
        if getattr(request.app.state, "feed", None) is None:
            request.app.state.feed = PageFeed(pool)
        return request.app.state.feed

    def from_dashboard(request: Request) -> None:
        # A cross-site form can send multipart, but not this header without a CORS preflight we never allow.
        if request.headers.get("x-requested-with") != "dashboard":
            raise HTTPException(403, "header X-Requested-With: dashboard wajib")

    @app.post("/v1/admin/pages", dependencies=[Depends(from_dashboard)])
    async def upload_page(file: UploadFile = File(...), profile: str = Form(...), user=Depends(current_user),
                          pool=Depends(db), ch=Depends(mq)):
        profiles = load_profiles(s.schemas_dir)
        if profile not in profiles or not users.can_open(user, profile):
            raise HTTPException(422, "jenis buku tidak dikenal atau bukan proyek Anda")
        view, is_new = await upload.receive(s, pool, ch, file, profiles[profile], str(uuid.uuid4()))
        await audit.record(pool, user["username"], "upload", view["page_id"], {"duplicate": not is_new})
        return JSONResponse(view | {"duplicate": not is_new}, status_code=202 if is_new else 200)

    @app.get("/v1/admin/pages")
    async def list_pages(profile: str | None = None,
                         status: Literal["queued", "processing", "done", "failed"] | None = None,
                         gate: Literal["green", "yellow", "red"] | None = None,
                         review_status: Annotated[Literal["none", "approved", "rephoto"] | None, Query(alias="review")] = None,
                         since: AwareDatetime | None = None, until: AwareDatetime | None = None,
                         page_id: Annotated[list[uuid.UUID] | None, Query(max_length=200)] = None,
                         limit: Annotated[int, Query(ge=1, le=200)] = 50, offset: Annotated[int, Query(ge=0)] = 0,
                         user=Depends(current_user), pool=Depends(db)):
        items, total = await pages.search(pool, profiles=review.visible_profiles(user, profile), status=status, gate=gate,
                                          review=review_status, since=since, until=until, limit=limit, offset=offset,
                                          page_ids=page_id)
        return {"items": items, "total": total}

    @app.get("/v1/admin/pages/{page_id}/events")
    async def page_events(page_id: str, user=Depends(current_user), pool=Depends(db)):
        rec = await review.open_page(pool, user, page_id)
        return await events.for_page(pool, rec["page_id"])

    @app.get("/v1/admin/overview")
    async def overview(user=Depends(current_user), pool=Depends(db), ch=Depends(mq)):
        return await monitor.overview(pool, ch, s, review.visible_profiles(user, None))

    @app.get("/v1/admin/health", dependencies=[Depends(admin)])
    async def system_health(request: Request, pool=Depends(db), ch=Depends(mq)):
        cached = getattr(request.app.state, "health", None)
        if cached is None or time.monotonic() - cached[0] >= HEALTH_CACHE_S:
            result = await monitor.system_health(pool, ch, s)
            result["clock"] = (await request.app.state.clock_status(request)).as_dict()
            cached = request.app.state.health = (time.monotonic(), result)
        return cached[1]

    @app.get("/v1/admin/logs", dependencies=[Depends(admin)])
    async def logs(page_id: uuid.UUID | None = None, profile: str | None = None,
                   stage: Literal[STAGES] | None = None, level: Annotated[list[Literal[LEVELS]] | None, Query()] = None,
                   since: AwareDatetime | None = None, until: AwareDatetime | None = None,
                   before_id: int | None = None, limit: Annotated[int, Query(ge=1, le=500)] = 100, pool=Depends(db)):
        return await events.search(pool, page_id=page_id, profile=profile, stage=stage, levels=level, since=since,
                                   until=until, before_id=before_id, limit=limit)

    @app.get("/v1/admin/config", dependencies=[Depends(admin)])
    async def config(pool=Depends(db)):
        return await monitor.configuration(pool, s)

    @app.get("/v1/admin/stream")
    async def stream(request: Request, user=Depends(current_user), pool=Depends(db)):
        return StreamingResponse(
            changes(feed_of(request, pool), pool, request.cookies.get(session.COOKIE), user, below),
            media_type="text/event-stream", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


async def changes(feed: PageFeed, pool, token: str, user, below: int, ping_s: float = PING_S):
    """SSE text for one browser. It ends when the session does or the feed is interrupted; the browser then
    reconnects by itself, and reloads its data on `ready` because changes in between were missed."""
    q = await feed.subscribe()
    try:
        checked = time.monotonic()
        yield "retry: 3000\nevent: ready\ndata: {}\n\n"
        while True:
            try:
                change = await feed.next(q, ping_s)
            except TimeoutError:
                change = {}
            if change is None:
                return
            if time.monotonic() - checked >= ping_s:
                user, checked = await users.session_user(pool, token), time.monotonic()
                if user is None:
                    return
            if not change:
                yield ": ping\n\n"
            elif users.can_open(user, change["profile"]):
                yield f"event: page\ndata: {json.dumps(change | {'needs_review': monitor.needs_review(change, below)})}\n\n"
    finally:
        feed.unsubscribe(q)
