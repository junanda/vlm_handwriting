"""Review API for validators (brief D.3.6, D.4): the queue of pages that need a person, one page with
its photo and model output, and the decision. Every view and decision goes to the audit log.

    POST /v1/review/login            {"username", "password"} -> session cookie
    POST /v1/review/logout
    GET  /v1/review/me
    GET  /v1/review/pages            ?queue=todo|done&gate=red|yellow|green&profile=&limit=&offset=
    GET  /v1/review/pages/{id}       page, model output, saved correction, schema, issues
    GET  /v1/review/pages/{id}/image the photo (HEIC converted to JPEG for the browser)
    POST /v1/review/pages/{id}/check corrected data -> remaining validation issues
    POST /v1/review/pages/{id}       {"decision": "approve"|"rephoto", "data", "note", "version", "accept_issues"}
    GET  /v1/review/pages/{id}/audit audit entries for the page

The queue holds done pages with a yellow or red gate, failed pages, and a REVIEW_SAMPLE_PCT spot check
of green pages. Reviewers only see their own projects; admins see all.
"""

import asyncio
import io
import re
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse
from PIL import Image, ImageOps
from pydantic import BaseModel, Field

from . import audit, auth, store
from .config import Settings
from .schema_registry import load_profiles
from .validator import validate

COOKIE = "ocr_review"
LOGIN_FAILS_MAX, LOGIN_FAILS_WINDOW = 5, timedelta(minutes=15)
DATA_KEYS = ("document_type", "page_number_detected", "header_context", "extracted_records")
BROWSER_FORMATS = {".jpg", ".jpeg", ".png", ".webp"}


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


def sample_sql(alias: str = "p", param: str = "$2") -> str:
    """Green pages picked for the spot check: stable per page, about REVIEW_SAMPLE_PCT of them."""
    return f"get_byte(decode(md5({alias}.page_id::text), 'hex'), 0) < {param}"


def sample_below(pct: float) -> int:
    return round(pct * 256 / 100)


def _path(p: str) -> str:
    return re.sub(r"\.(\d+)(?=\.|$)", r"[\1]", p)


def issues_of(rec) -> list[dict]:
    """Structured issues from the stored reasons ('path: message')."""
    out = []
    for reason in rec["review_reasons"] or []:
        path, sep, msg = reason.partition(": ")
        out.append({"path": _path(path), "message": msg} if sep else {"path": "(halaman)", "message": reason})
    if rec["status"] == store.FAILED and rec["error"] and not out:
        out.append({"path": "(proses)", "message": rec["error"]})
    return out


def model_data(rec, profile: dict) -> dict:
    """What the model read, as editable data. A failed page with no output starts empty."""
    r = rec["result"] or {}
    meta = r.get("document_metadata") or {}
    schema = profile["output_schema"]["properties"]
    header = {k: ([] if v.get("type") == "array" else None)
              for k, v in schema["header_context"].get("properties", {}).items()}
    return {
        "document_type": meta.get("document_type") or profile["allowed_document_types"][0],
        "page_number_detected": meta.get("page_number_detected"),
        "header_context": r.get("header_context") or header,
        "extracted_records": r.get("extracted_records") or [],
    }


def clean(data: dict) -> dict:
    """Keep the schema's top-level keys; flags are cleared because a person has checked every field."""
    out = {k: data.get(k) for k in DATA_KEYS}
    recs = out["extracted_records"]
    if isinstance(recs, list):
        out["extracted_records"] = [dict(r, field_flags=[]) if isinstance(r, dict) else r for r in recs]
    return out


def changed_paths(a, b, prefix="") -> list[str]:
    if isinstance(a, dict) and isinstance(b, dict):
        return [p for k in sorted(set(a) | set(b)) if k != "field_flags"
                for p in changed_paths(a.get(k), b.get(k), f"{prefix}.{k}" if prefix else k)]
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        return [p for i, (x, y) in enumerate(zip(a, b)) for p in changed_paths(x, y, f"{prefix}[{i}]")]
    return [] if a == b else [prefix or "(root)"]


def check(data: dict, profile: dict) -> list[dict]:
    report = validate(data, profile)
    return [{"path": _path(i.path), "message": i.message, "kind": i.kind}
            for i in report.issues if i.severity == "error"]


def _jpeg(path: Path) -> bytes:
    with Image.open(path) as img:
        img = ImageOps.exif_transpose(img).convert("RGB")
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=90)
        return buf.getvalue()


def add_routes(app: FastAPI, s: Settings, db) -> None:
    below = sample_below(s.review_sample_pct)

    async def current_user(request: Request, pool=Depends(db)):
        user = await auth.session_user(pool, request.cookies.get(COOKIE))
        if user is None:
            raise HTTPException(401, "belum masuk")
        return user

    def json_only(request: Request) -> None:
        # With SameSite=Strict this blocks cross-site form posts; JSON needs a CORS preflight we never allow.
        if not request.headers.get("content-type", "").startswith("application/json"):
            raise HTTPException(415, "pakai application/json")

    async def open_page(page_id: str, user, pool):
        try:
            rec = await store.get_page(pool, str(uuid.UUID(page_id)))
        except ValueError:
            rec = None
        if rec is None or not auth.can_open(user, rec["profile"]):
            raise HTTPException(404, "halaman tidak ditemukan")
        return rec

    def secure(request: Request) -> bool:
        if s.cookie_secure != "auto":
            return s.cookie_secure.lower() in ("1", "true", "yes")
        return request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"

    @app.post("/v1/review/login", dependencies=[Depends(json_only)])
    async def login(body: Login, request: Request, response: Response, pool=Depends(db)):
        fails = await pool.fetchval(
            "SELECT count(*) FROM audit_log WHERE actor = $1 AND action = 'login_failed' AND at > now() - $2::interval",
            body.username, LOGIN_FAILS_WINDOW)
        if fails >= LOGIN_FAILS_MAX:
            raise HTTPException(429, "terlalu banyak percobaan gagal; coba lagi 15 menit lagi")
        user = await auth.authenticate(pool, body.username, body.password)
        if user is None:
            await audit.record(pool, body.username, "login_failed")
            raise HTTPException(401, "nama pengguna atau password salah")
        token = await auth.open_session(pool, user["username"], s.review_session_h)
        await audit.record(pool, user["username"], "login")
        response.set_cookie(COOKIE, token, max_age=int(s.review_session_h * 3600), httponly=True,
                            samesite="strict", secure=secure(request), path="/")
        return {"username": user["username"], "role": user["role"]}

    @app.post("/v1/review/logout")
    async def logout(request: Request, response: Response, pool=Depends(db)):
        user = await auth.session_user(pool, request.cookies.get(COOKIE))
        await auth.close_session(pool, request.cookies.get(COOKIE))
        if user:
            await audit.record(pool, user["username"], "logout")
        response.delete_cookie(COOKIE, path="/")
        return {"ok": True}

    @app.get("/v1/review/me")
    async def me(request: Request, user=Depends(current_user)):
        profiles = load_profiles(s.schemas_dir)
        allowed = [n for n in profiles if auth.can_open(user, n)]
        clock = await request.app.state.clock_status(request)
        return {"username": user["username"], "role": user["role"],
                "profiles": [{"name": n, "project_name": profiles[n]["project_name"]} for n in allowed],
                "clock": clock.as_dict()}

    @app.get("/v1/review/pages")
    async def queue(queue: Literal["todo", "done"] = "todo", gate: Literal["red", "yellow", "green"] | None = None,
                    profile: str | None = None, limit: int = 50, offset: int = 0,
                    user=Depends(current_user), pool=Depends(db)):
        allowed = None if user["role"] == "admin" else list(user["projects"])
        if profile:
            allowed = [profile] if allowed is None or profile in allowed else []
        needs = f"(p.status = 'failed' OR p.gate IN ('yellow', 'red') OR (p.gate = 'green' AND {sample_sql()}))"
        base = f"""FROM pages p WHERE p.status IN ('done', 'failed')
                   AND ($1::text[] IS NULL OR p.profile = ANY($1)) AND {needs}"""
        if queue == "todo":
            where, order = "p.review_status IS NULL", "(p.priority = 'high') DESC, p.created_at"
        else:
            where, order = "p.review_status IS NOT NULL", "p.reviewed_at DESC"
        rows = await pool.fetch(
            f"""SELECT p.page_id, p.profile, p.priority, p.status, p.gate, p.review_status, p.reviewed_by,
                       p.reviewed_at, p.created_at, p.finished_at, jsonb_array_length(p.review_reasons) AS n_issues
                {base} AND {where} AND ($3::text IS NULL OR p.gate = $3)
                ORDER BY {order} LIMIT $4 OFFSET $5""",
            allowed, below, gate, max(1, min(limit, 200)), max(0, offset))
        counts = await pool.fetchrow(
            f"""SELECT count(*) FILTER (WHERE p.gate = 'red') AS red,
                       count(*) FILTER (WHERE p.gate = 'yellow') AS yellow,
                       count(*) FILTER (WHERE p.gate = 'green') AS green
                {base} AND p.review_status IS NULL""", allowed, below)
        iso = lambda v: v.isoformat(timespec="seconds") if v else None  # noqa: E731
        return {
            "items": [{"page_id": str(r["page_id"]), "profile": r["profile"], "priority": r["priority"],
                       "status": r["status"], "gate": r["gate"], "review_status": r["review_status"],
                       "reviewed_by": r["reviewed_by"], "reviewed_at": iso(r["reviewed_at"]),
                       "created_at": iso(r["created_at"]), "finished_at": iso(r["finished_at"]),
                       "n_issues": r["n_issues"]} for r in rows],
            "todo": dict(counts),
        }

    @app.get("/v1/review/pages/{page_id}")
    async def page(page_id: str, user=Depends(current_user), pool=Depends(db)):
        rec = await open_page(page_id, user, pool)
        profile = load_profiles(s.schemas_dir)[rec["profile"]]
        await audit.record(pool, user["username"], "view", rec["page_id"])
        result = rec["result"] or {}
        return {
            "page": store.public_view(rec) | {
                "reviewed_by": rec["reviewed_by"], "version": rec["review_version"],
                "photo_deleted_at": rec["photo_deleted_at"].isoformat(timespec="seconds") if rec["photo_deleted_at"] else None},
            "profile": {"name": rec["profile"], "project_name": profile["project_name"],
                        "output_schema": profile["output_schema"]},
            "model": {"data": model_data(rec, profile), "name": result.get("model"),
                      "pipeline": result.get("pipeline", "pola1"), "ocr_text": result.get("ocr_text"),
                      "quality": result.get("quality"), "processed_at": result.get("processed_at")},
            "reviewed": rec["reviewed"],
            "issues": issues_of(rec),
        }

    @app.get("/v1/review/pages/{page_id}/image")
    async def image(page_id: str, user=Depends(current_user), pool=Depends(db)):
        rec = await open_page(page_id, user, pool)
        path = Path(rec["path"])
        if rec["photo_deleted_at"] or not path.exists():
            raise HTTPException(410, "foto sudah dihapus dari server sesuai aturan retensi")
        headers = {"Cache-Control": "private, max-age=600"}
        if path.suffix.lower() in BROWSER_FORMATS:
            return FileResponse(path, headers=headers)
        return Response(await asyncio.to_thread(_jpeg, path), media_type="image/jpeg", headers=headers)

    @app.post("/v1/review/pages/{page_id}/check", dependencies=[Depends(json_only)])
    async def check_data(page_id: str, body: Check, user=Depends(current_user), pool=Depends(db)):
        rec = await open_page(page_id, user, pool)
        return {"issues": check(clean(body.data), load_profiles(s.schemas_dir)[rec["profile"]])}

    @app.post("/v1/review/pages/{page_id}", dependencies=[Depends(json_only)])
    async def decide(page_id: str, body: Decision, user=Depends(current_user), pool=Depends(db)):
        rec = await open_page(page_id, user, pool)
        if rec["status"] not in (store.DONE, store.FAILED):
            raise HTTPException(409, f"halaman belum selesai diproses (status: {rec['status']})")
        profile = load_profiles(s.schemas_dir)[rec["profile"]]
        detail: dict = {"version": body.version + 1}
        reviewed = None
        if body.decision == "approve":
            if body.data is None:
                raise HTTPException(422, "data hasil koreksi wajib dikirim")
            reviewed = clean(body.data)
            issues = check(reviewed, profile)
            if any(i["kind"] == "schema" for i in issues):
                raise HTTPException(422, {"message": "data tidak sesuai skema", "issues": issues})
            if issues and not body.accept_issues:
                raise HTTPException(409, {"message": "masih ada isian yang melanggar aturan", "issues": issues})
            before = rec["reviewed"] or model_data(rec, profile)
            detail |= {"changed": changed_paths(before, reviewed), "accepted_issues": [i["path"] for i in issues]}
        elif not (body.note or "").strip():
            raise HTTPException(422, "tulis alasan foto ulang")

        async with pool.acquire() as conn, conn.transaction():
            done = await conn.fetchval(
                """UPDATE pages SET review_status = $2, reviewed = $3, review_note = $4, reviewed_by = $5,
                          reviewed_at = now(), review_version = review_version + 1
                   WHERE page_id = $1 AND review_version = $6 RETURNING review_version""",
                rec["page_id"], "approved" if body.decision == "approve" else "rephoto", reviewed,
                (body.note or "").strip() or None, user["username"], body.version)
            if done is None:
                latest = await conn.fetchrow("SELECT reviewed_by, review_version FROM pages WHERE page_id = $1",
                                             rec["page_id"])
                raise HTTPException(409, {"message": f"halaman ini baru saja direview oleh {latest['reviewed_by']}; "
                                                     "muat ulang untuk melihat versinya",
                                          "version": latest["review_version"]})
            await audit.record(conn, user["username"], body.decision, rec["page_id"], detail)
        return store.public_view(await store.get_page(pool, str(rec["page_id"]))) | {"version": done}

    @app.get("/v1/review/pages/{page_id}/audit")
    async def page_audit(page_id: str, user=Depends(current_user), pool=Depends(db)):
        rec = await open_page(page_id, user, pool)
        return await audit.for_page(pool, rec["page_id"])
