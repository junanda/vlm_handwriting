"""Dashboard API (docs/prd-dashboard.md). Uses the review login; reviewers only see their own projects.

    POST /v1/admin/pages              multipart: file, profile. Needs the header X-Requested-With: dashboard
    GET  /v1/admin/pages              ?profile=&status=&gate=&review=none|approved|rephoto&since=&until=&page_id=
                                      &limit=&offset=
    GET  /v1/admin/export             ?format=csv|json and the filters of /pages: a file with the data, audited
    GET  /v1/admin/pages/{id}/events  timeline of one page
    GET  /v1/admin/overview           counts, pages in progress, queue
    GET  /v1/admin/stats              figures of the last 7 days for the dashboard cards
    GET  /v1/admin/stream             Server-Sent Events: page changes
  Admins only:
    GET  /v1/admin/health             PostgreSQL, RabbitMQ, model servers, workers, disk, clock
    GET  /v1/admin/logs               ?page_id=&profile=&stage=&level=&since=&until=&before_id=&limit=
    GET  /v1/admin/unread             pages that ended without a result
    POST /v1/admin/pages/requeue      {"page_ids": [...]} or {} for all of those: read them again
    GET  /v1/admin/audit              ?actor=&action=&page_id=&since=&until=&limit=&offset=: who did what
    GET  /v1/admin/audit/actors       names to filter by
    GET  /v1/admin/audit/verify       checks the hash chain of the whole audit log
    GET  /v1/admin/config             model settings in effect, where they come from, and earlier versions
    PUT  /v1/admin/config             {"base_version", "settings": {...}} or {"base_version", "restore": version}
    GET  /v1/admin/config/servers     servers to choose from and the models they offer
    POST /v1/admin/config/test        {"page_id", "settings"}: a worker reads that page with these settings
    GET  /v1/admin/config/test/{id}   its progress and result
    GET  /v1/admin/document-types     every type with its version and number of pages
    POST /v1/admin/document-types     a definition: a new type
    GET  /v1/admin/validators         names of the active validators, to choose from for a new type
    GET  /v1/admin/document-types/{name}            ?version=: the definition, its versions, and who may check it
    POST /v1/admin/document-types/{name}/versions   {"base_version", "definition"}
    POST /v1/admin/document-types/{name}/archive    {"base_version", "active": false} or true to use it again
    POST /v1/admin/document-types/test              multipart "file", "definition" (JSON) and "name" of a saved type: a
                                                    worker reads the photo with it; nothing is saved
    GET  /v1/admin/document-types/test/{id}         its progress and result
    POST /v1/admin/document-types/{name}/reviewers  {"usernames": [...]}: exactly these validators

One page with its data and photo comes from /v1/review/pages/{id}, which also logs the view.
"""

import json
import time
import uuid
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError, model_validator

from ..adapters.db import audit, document_types, events, pages, users
from ..adapters.db.feed import PageFeed
from ..config import Settings
from ..domain.document_type import OUTSIDE, TYPES, WRITINGS
from ..domain.events import LEVELS, STAGES
from ..domain.sampling import sample_below
from ..services import document_types as types
from ..services import export, model_config, monitor, requeue, review, stats
from . import session, upload

PING_S = 15
HEALTH_CACHE_S = 10
Side = Annotated[int, Field(ge=512, le=4096)]
Name = Annotated[str, Field(min_length=1, max_length=300)]


class ModelValues(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pipeline_mode: Literal["pola1", "pola2"]
    vlm_base_url: Name
    vlm_model: Name
    img_max_side: Side
    ocr_base_url: Name
    ocr_model: Name
    ocr_max_side: Side
    ocr_word_conf: Annotated[float, Field(ge=0, le=1)]


class ConfigChange(BaseModel):
    base_version: Annotated[int, Field(ge=0)]
    settings: ModelValues | None = None
    restore: Annotated[int, Field(ge=0)] | None = None

    @model_validator(mode="after")
    def one_of(self):
        if (self.settings is None) == (self.restore is None):
            raise ValueError("isi settings atau restore, salah satu")
        return self


class Requeue(BaseModel):
    model_config = ConfigDict(extra="forbid")  # a misspelled page_ids must not mean "all"
    page_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=200)] | None = None


class ConfigTest(BaseModel):
    page_id: uuid.UUID
    settings: ModelValues


Text = Annotated[str, Field(max_length=5000)]
Key = Annotated[str, Field(max_length=100)]
Limit = int | Annotated[float, Field(allow_inf_nan=False)]


class TypeField(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: Key | None = None  # empty for a new field: made from the label
    label: Text
    type: Literal[TYPES]
    required: bool = False
    options: Annotated[list[Text], Field(max_length=200)] | None = None
    outside: Literal[OUTSIDE] | None = None
    min: Limit | None = None
    max: Limit | None = None
    mask: Text | None = None


class TypeCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["kali", "jumlah", "total"]
    a: Key | None = None
    b: Key | None = None
    c: Key | None = None
    d: Key | None = None
    e: Key | None = None


class TypeDefinition(BaseModel):
    """The shape only; what is wrong with the content is answered per field by domain/document_type.py."""
    model_config = ConfigDict(extra="forbid")
    title: Text
    writing: Literal[WRITINGS] = "tangan"
    hint: Text = ""
    head: Annotated[list[TypeField], Field(max_length=200)] = []
    rows: Annotated[list[TypeField], Field(max_length=200)] = []
    checks: Annotated[list[TypeCheck], Field(max_length=100)] = []


class TypeVersion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    base_version: Annotated[int, Field(ge=1)]
    definition: TypeDefinition


class TypeActive(BaseModel):
    model_config = ConfigDict(extra="forbid")
    base_version: Annotated[int, Field(ge=1)]
    active: bool


class TypeReviewers(BaseModel):
    model_config = ConfigDict(extra="forbid")
    usernames: Annotated[list[Annotated[str, Field(max_length=64)]], Field(max_length=500)]


def add_routes(app: FastAPI, s: Settings, db, mq) -> None:
    current_user = session.current_user(db)
    admin = session.admin_only(current_user)
    below = sample_below(s.review_sample_pct)

    @app.exception_handler(model_config.ConfigError)
    async def config_refused(request: Request, exc: model_config.ConfigError):
        return JSONResponse({"detail": str(exc)}, status_code=409 if isinstance(exc, model_config.Conflict) else 422)

    @app.exception_handler(export.ExportRefused)
    async def export_refused(request: Request, exc: export.ExportRefused):
        return JSONResponse({"detail": str(exc)}, status_code=422)

    @app.exception_handler(requeue.NothingToRead)
    async def nothing_to_read(request: Request, exc: requeue.NothingToRead):
        return JSONResponse({"detail": str(exc)}, status_code=409)

    @app.exception_handler(types.Refused)
    async def type_refused(request: Request, exc: types.Refused):
        code = {types.Unknown: 404, types.Conflict: 409}.get(type(exc), 422)
        return JSONResponse({"detail": {"message": str(exc), "errors": exc.errors} if exc.errors else str(exc)}, status_code=code)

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
        profiles = await document_types.latest(pool)
        if profile not in profiles or not users.can_open(user, profile):
            raise HTTPException(422, "jenis dokumen tidak dikenal atau bukan proyek Anda")
        if not profiles[profile]["active"]:
            raise HTTPException(422, "jenis dokumen ini sudah diarsipkan")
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

    @app.get("/v1/admin/export")
    async def export_data(format: Literal["csv", "json"], profile: str | None = None,
                          status: Literal["queued", "processing", "done", "failed"] | None = None,
                          gate: Literal["green", "yellow", "red"] | None = None,
                          review_status: Annotated[Literal["none", "approved", "rephoto"] | None, Query(alias="review")] = None,
                          since: AwareDatetime | None = None, until: AwareDatetime | None = None,
                          user=Depends(current_user), pool=Depends(db)):
        f = await export.export(pool, user["username"], fmt=format,
                                visible=review.visible_profiles(user, profile), status=status, gate=gate,
                                review=review_status, since=since, until=until)
        return Response(f.content, media_type=f.media_type, headers={
            "Content-Disposition": f'attachment; filename="{f.filename}"', "Cache-Control": "no-store",
            "X-Export-Pages": str(f.pages), "X-Export-Skipped": str(f.skipped), "X-Export-Unapproved": str(f.unapproved)})

    @app.get("/v1/admin/pages/{page_id}/events")
    async def page_events(page_id: str, user=Depends(current_user), pool=Depends(db)):
        rec = await review.open_page(pool, user, page_id)
        return await events.for_page(pool, rec["page_id"])

    @app.get("/v1/admin/overview")
    async def overview(user=Depends(current_user), pool=Depends(db), ch=Depends(mq)):
        return await monitor.overview(pool, ch, s, review.visible_profiles(user, None))

    @app.get("/v1/admin/stats")
    async def week_stats(user=Depends(current_user), pool=Depends(db)):
        return await stats.summary(pool, s, review.visible_profiles(user, None))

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

    @app.get("/v1/admin/unread", dependencies=[Depends(admin)])
    async def unread_pages(limit: Annotated[int, Query(ge=1, le=200)] = 5, pool=Depends(db)):
        items, total = await pages.unread(pool, limit)
        return {"items": items, "total": total}

    @app.post("/v1/admin/pages/requeue", dependencies=[Depends(session.json_only)])
    async def read_again(body: Requeue, user=Depends(admin), pool=Depends(db), ch=Depends(mq)):
        return await requeue.requeue(s, pool, ch, user["username"],
                                     [str(p) for p in body.page_ids] if body.page_ids else None)

    @app.get("/v1/admin/audit", dependencies=[Depends(admin)])
    async def audit_log(actor: Annotated[str | None, Query(max_length=64)] = None,
                        action: Literal[audit.ACTIONS] | None = None, page_id: uuid.UUID | None = None,
                        since: AwareDatetime | None = None, until: AwareDatetime | None = None,
                        limit: Annotated[int, Query(ge=1, le=200)] = 15, offset: Annotated[int, Query(ge=0)] = 0,
                        pool=Depends(db)):
        items, total = await audit.search(pool, actor=actor, action=action, page_id=page_id, since=since, until=until,
                                          limit=limit, offset=offset)
        return {"items": items, "total": total}

    @app.get("/v1/admin/audit/actors", dependencies=[Depends(admin)])
    async def audit_actors(pool=Depends(db)):
        return await audit.actors(pool)

    @app.get("/v1/admin/audit/verify", dependencies=[Depends(admin)])
    async def verify_audit(pool=Depends(db)):
        ok, broken_id, checked = await audit.verify(pool)
        return {"ok": ok, "broken_id": broken_id, "checked": checked}

    @app.get("/v1/admin/config", dependencies=[Depends(admin)])
    async def config(pool=Depends(db)):
        return await monitor.configuration(pool, s)

    @app.put("/v1/admin/config", dependencies=[Depends(session.json_only)])
    async def change_config(request: Request, body: ConfigChange, user=Depends(admin), pool=Depends(db)):
        await model_config.change(pool, s, user["username"], base=body.base_version, restore=body.restore,
                                  values=body.settings.model_dump() if body.settings else None)
        request.app.state.health = None  # it may be about another server now
        return await monitor.configuration(pool, s)

    @app.get("/v1/admin/config/servers", dependencies=[Depends(admin)])
    async def config_servers():
        return await model_config.servers(s)

    @app.post("/v1/admin/config/test", status_code=202, dependencies=[Depends(session.json_only)])
    async def test_config(body: ConfigTest, user=Depends(admin), pool=Depends(db)):
        return {"test_id": await model_config.request_test(pool, s, user, str(body.page_id), body.settings.model_dump(),
                                                           monitor.WORKER_ALIVE_S)}

    @app.get("/v1/admin/config/test/{test_id}", dependencies=[Depends(admin)])
    async def config_test(test_id: uuid.UUID, pool=Depends(db)):
        view = await model_config.test_view(pool, s, test_id)
        if view is None:
            raise HTTPException(404, "uji tidak ditemukan")
        return view

    @app.get("/v1/admin/document-types", dependencies=[Depends(admin)])
    async def type_list(pool=Depends(db)):
        return await types.listing(pool)

    @app.post("/v1/admin/document-types", status_code=201, dependencies=[Depends(session.json_only)])
    async def type_create(body: TypeDefinition, user=Depends(admin), pool=Depends(db)):
        return await types.view(pool, await types.create(pool, user["username"], body.model_dump()))

    @app.get("/v1/admin/validators", dependencies=[Depends(admin)])
    async def validator_names(pool=Depends(db)):
        return await document_types.validators(pool)

    @app.post("/v1/admin/document-types/test", status_code=202, dependencies=[Depends(from_dashboard)])
    async def type_test(file: UploadFile = File(...), definition: str = Form(...), name: str | None = Form(None),
                        user=Depends(admin), pool=Depends(db)):
        try:
            sent = TypeDefinition.model_validate_json(definition)
        except ValidationError:
            raise HTTPException(422, "definisi jenis dokumen tidak bisa dibaca") from None
        name, ready = await types.prepare_trial(pool, name, sent.model_dump(), monitor.WORKER_ALIVE_S)
        photo = await upload.receive_trial(s, file)
        return {"test_id": await types.start_trial(pool, s, user["username"], name, ready, photo)}

    @app.get("/v1/admin/document-types/test/{test_id}", dependencies=[Depends(admin)])
    async def type_test_view(test_id: uuid.UUID, pool=Depends(db)):
        return await types.trial_view(pool, s, test_id)

    @app.get("/v1/admin/document-types/{name}", dependencies=[Depends(admin)])
    async def type_view(name: str, version: int | None = None, pool=Depends(db)):
        return await types.view(pool, name, version)

    @app.post("/v1/admin/document-types/{name}/versions", dependencies=[Depends(session.json_only)])
    async def type_save(name: str, body: TypeVersion, user=Depends(admin), pool=Depends(db)):
        await types.save(pool, user["username"], name, body.base_version, body.definition.model_dump())
        return await types.view(pool, name)

    @app.post("/v1/admin/document-types/{name}/archive", dependencies=[Depends(session.json_only)])
    async def type_archive(name: str, body: TypeActive, user=Depends(admin), pool=Depends(db)):
        await types.set_active(pool, user["username"], name, body.base_version, body.active)
        return await types.view(pool, name)

    @app.post("/v1/admin/document-types/{name}/reviewers", dependencies=[Depends(session.json_only)])
    async def type_reviewers(name: str, body: TypeReviewers, user=Depends(admin), pool=Depends(db)):
        await types.set_reviewers(pool, user["username"], name, body.usernames)
        return await types.view(pool, name)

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
