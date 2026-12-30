"""Review API for validators (brief D.3.6, D.4): the queue of pages that need a person, one page with
its photo and model output, and the decision. Every view and decision goes to the audit log.

    POST /v1/review/login            {"username", "password"} -> session cookie
    POST /v1/review/logout
    GET  /v1/review/me
    GET  /v1/review/pages            ?queue=todo|done&gate=red|yellow|green&profile=&limit=&offset=
    GET  /v1/review/pages/{id}       page, model output, saved correction, schema, issues, boxes
    GET  /v1/review/pages/{id}/locations  only the boxes
    GET  /v1/review/pages/{id}/image the photo (HEIC converted to JPEG for the browser)
    POST /v1/review/pages/{id}/check corrected data -> remaining validation issues
    POST /v1/review/pages/{id}       {"decision": "approve"|"rephoto", "data", "note", "version", "accept_issues"}
    GET  /v1/review/pages/{id}/audit audit entries for the page

The queue holds done pages with a yellow or red gate, failed pages, and a REVIEW_SAMPLE_PCT spot check
of green pages. Reviewers only see their own projects; admins see all.
"""

import asyncio
import io
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from PIL import Image, ImageOps
from pydantic import BaseModel, Field

from ..adapters.db import audit, document_types, pages, reviews, users
from ..config import Settings
from ..domain.sampling import sample_below
from ..services import review
from . import session
from .session import COOKIE

BROWSER_FORMATS = {".jpg", ".jpeg", ".png", ".webp"}
STATUS_CODES = {review.BadCredentials: 401, review.PageNotFound: 404, review.DecisionConflict: 409,
                review.InvalidDecision: 422, review.TooManyLogins: 429}


class Login(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class Check(BaseModel):
    data: dict


class Decision(BaseModel):
    decision: Literal["approve", "rephoto"]
    data: dict | None = None
    note: str | None = Field(None, max_length=2000)
    version: int
    accept_issues: bool = False


def _jpeg(path: Path) -> bytes:
    with Image.open(path) as img:
        img = ImageOps.exif_transpose(img).convert("RGB")
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=90)
        return buf.getvalue()


def add_routes(app: FastAPI, s: Settings, db) -> None:
    below = sample_below(s.review_sample_pct)

    @app.exception_handler(review.ReviewError)
    async def refused(request: Request, exc: review.ReviewError):
        return JSONResponse({"detail": exc.detail}, status_code=STATUS_CODES[type(exc)])

    current_user = session.current_user(db)

    def secure(request: Request) -> bool:
        if s.cookie_secure != "auto":
            return s.cookie_secure.lower() in ("1", "true", "yes")
        return request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"

    @app.post("/v1/review/login", dependencies=[Depends(session.json_only)])
    async def login(body: Login, request: Request, response: Response, pool=Depends(db)):
        user, token = await review.login(pool, body.username, body.password, s.review_session_h)
        response.set_cookie(COOKIE, token, max_age=int(s.review_session_h * 3600), httponly=True,
                            samesite="strict", secure=secure(request), path="/")
        return {"username": user["username"], "role": user["role"]}

    @app.post("/v1/review/logout")
    async def logout(request: Request, response: Response, pool=Depends(db)):
        user = await users.session_user(pool, request.cookies.get(COOKIE))
        await users.close_session(pool, request.cookies.get(COOKIE))
        if user:
            await audit.record(pool, user["username"], "logout")
        response.delete_cookie(COOKIE, path="/")
        return {"ok": True}

    @app.get("/v1/review/me")
    async def me(request: Request, user=Depends(current_user), pool=Depends(db)):
        profiles = await document_types.latest(pool)
        allowed = [n for n in profiles if users.can_open(user, n)]
        clock = await request.app.state.clock_status(request)
        return {"username": user["username"], "role": user["role"],
                "profiles": [{"name": n, "project_name": profiles[n]["project_name"],
                              "active": profiles[n]["active"]} for n in allowed],
                "clock": clock.as_dict()}

    @app.get("/v1/review/pages")
    async def queue(queue: Literal["todo", "done"] = "todo", gate: Literal["red", "yellow", "green"] | None = None,
                    profile: str | None = None, limit: int = 50, offset: int = 0,
                    user=Depends(current_user), pool=Depends(db)):
        rows, todo = await reviews.queue(
            pool, profiles=review.visible_profiles(user, profile), below=below, reviewed=queue == "done", gate=gate,
            limit=max(1, min(limit, 200)), offset=max(0, offset))
        iso = lambda v: v.isoformat(timespec="seconds") if v else None  # noqa: E731
        return {
            "items": [{"page_id": str(r["page_id"]), "profile": r["profile"], "priority": r["priority"],
                       "status": r["status"], "gate": r["gate"], "review_status": r["review_status"],
                       "reviewed_by": r["reviewed_by"], "reviewed_at": iso(r["reviewed_at"]),
                       "created_at": iso(r["created_at"]), "finished_at": iso(r["finished_at"]),
                       "n_issues": r["n_issues"]} for r in rows],
            "todo": todo,
        }

    @app.get("/v1/review/pages/{page_id}")
    async def page(page_id: str, user=Depends(current_user), pool=Depends(db)):
        rec = await review.open_page(pool, user, page_id)
        profile = await document_types.of_page(pool, rec)
        await audit.record(pool, user["username"], "view", rec["page_id"])
        result = rec["result"] or {}
        return {
            "page": pages.public_view(rec) | {
                "reviewed_by": rec["reviewed_by"], "version": rec["review_version"], "config_version": rec["config_version"],
                "photo_deleted_at": rec["photo_deleted_at"].isoformat(timespec="seconds") if rec["photo_deleted_at"] else None},
            "profile": {"name": rec["profile"], "project_name": profile["project_name"],
                        "output_schema": profile["output_schema"], "labels": profile.get("labels", {}),
                        "money_fields": profile.get("money_fields", [])},
            "model": {"data": review.model_data(rec, profile), "name": result.get("model"),
                      "pipeline": result.get("pipeline", "pola1"), "ocr_text": result.get("ocr_text"),
                      "quality": result.get("quality"), "processed_at": result.get("processed_at")},
            "reviewed": rec["reviewed"],
            "issues": review.issues_of(rec),
            "locations": rec["locations"],
        }

    @app.get("/v1/review/pages/{page_id}/locations")
    async def locations(page_id: str, user=Depends(current_user), pool=Depends(db)):
        """For a page that was opened before its boxes were found. Not a new view, so not in the audit log."""
        return (await review.open_page(pool, user, page_id))["locations"]

    @app.get("/v1/review/pages/{page_id}/image")
    async def image(page_id: str, user=Depends(current_user), pool=Depends(db)):
        rec = await review.open_page(pool, user, page_id)
        path = Path(rec["path"])
        if rec["photo_deleted_at"] or not path.exists():
            raise HTTPException(410, "foto sudah dihapus dari server sesuai aturan retensi")
        headers = {"Cache-Control": "private, max-age=600"}
        if path.suffix.lower() in BROWSER_FORMATS:
            return FileResponse(path, headers=headers)
        return Response(await asyncio.to_thread(_jpeg, path), media_type="image/jpeg", headers=headers)

    @app.post("/v1/review/pages/{page_id}/check", dependencies=[Depends(session.json_only)])
    async def check_data(page_id: str, body: Check, user=Depends(current_user), pool=Depends(db)):
        rec = await review.open_page(pool, user, page_id)
        return {"issues": review.check(review.clean(body.data), await document_types.of_page(pool, rec))}

    @app.post("/v1/review/pages/{page_id}", dependencies=[Depends(session.json_only)])
    async def decide(page_id: str, body: Decision, user=Depends(current_user), pool=Depends(db)):
        rec = await review.open_page(pool, user, page_id)
        profile = await document_types.of_page(pool, rec)
        done = await review.decide(pool, user, rec, profile, decision=body.decision, data=body.data, note=body.note,
                                   version=body.version, accept_issues=body.accept_issues)
        return pages.public_view(await pages.get_page(pool, str(rec["page_id"]))) | {"version": done}

    @app.get("/v1/review/pages/{page_id}/audit")
    async def page_audit(page_id: str, user=Depends(current_user), pool=Depends(db)):
        rec = await review.open_page(pool, user, page_id)
        return await audit.for_page(pool, rec["page_id"])
