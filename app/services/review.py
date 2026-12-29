"""Review rules (brief D.3.6, D.4): who may open a page, what the reviewer edits, when a decision is
accepted. No HTTP here: refusals are ReviewError subclasses, which entrypoints/review_routes.py maps to status codes.
"""

import re
import uuid
from datetime import timedelta

from ..adapters.db import audit, pages, reviews, users
from ..domain.validator import validate

LOGIN_FAILS_MAX, LOGIN_FAILS_WINDOW = 5, timedelta(minutes=15)
DATA_KEYS = ("document_type", "page_number_detected", "header_context", "extracted_records")


class ReviewError(Exception):
    """A refused request. `detail` is the message for the reviewer, or a dict with "message" and context."""

    def __init__(self, detail: str | dict):
        super().__init__(detail)
        self.detail = detail


class BadCredentials(ReviewError):
    pass


class TooManyLogins(ReviewError):
    pass


class PageNotFound(ReviewError):
    pass


class InvalidDecision(ReviewError):
    pass


class DecisionConflict(ReviewError):
    pass


def _path(p: str) -> str:
    return re.sub(r"\.(\d+)(?=\.|$)", r"[\1]", p)


def issues_of(rec) -> list[dict]:
    """Structured issues from the stored reasons ('path: message')."""
    out = []
    for reason in rec["review_reasons"] or []:
        path, sep, msg = reason.partition(": ")
        out.append({"path": _path(path), "message": msg} if sep else {"path": "(halaman)", "message": reason})
    if rec["status"] == pages.FAILED and rec["error"] and not out:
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


async def login(pool, username: str, password: str, session_h: float):
    """The user and a new session token."""
    if await reviews.login_failures(pool, username, LOGIN_FAILS_WINDOW) >= LOGIN_FAILS_MAX:
        raise TooManyLogins("terlalu banyak percobaan gagal; coba lagi 15 menit lagi")
    user = await users.authenticate(pool, username, password)
    if user is None:
        await audit.record(pool, username, "login_failed")
        raise BadCredentials("nama pengguna atau password salah")
    token = await users.open_session(pool, user["username"], session_h)
    await audit.record(pool, user["username"], "login")
    return user, token


async def open_page(pool, user, page_id: str):
    try:
        rec = await pages.get_page(pool, str(uuid.UUID(page_id)))
    except ValueError:
        rec = None
    if rec is None or not users.can_open(user, rec["profile"]):
        raise PageNotFound("halaman tidak ditemukan")
    return rec


def visible_profiles(user, wanted: str | None) -> list[str] | None:
    """Projects to list for this user; None means all of them."""
    allowed = None if user["role"] == "admin" else list(user["projects"])
    if wanted:
        return [wanted] if allowed is None or wanted in allowed else []
    return allowed


async def decide(pool, user, rec, profile: dict, *, decision: str, data: dict | None, note: str | None,
                 version: int, accept_issues: bool) -> int:
    """Approve the corrected data or ask for a new photo. Returns the new review version."""
    if rec["status"] not in (pages.DONE, pages.FAILED):
        raise DecisionConflict(f"halaman belum selesai diproses (status: {rec['status']})")
    note = (note or "").strip() or None
    detail: dict = {"version": version + 1}
    reviewed = None
    if decision == "approve":
        if data is None:
            raise InvalidDecision("data hasil koreksi wajib dikirim")
        reviewed = clean(data)
        issues = check(reviewed, profile)
        if any(i["kind"] == "schema" for i in issues):
            raise InvalidDecision({"message": "data tidak sesuai skema", "issues": issues})
        if issues and not accept_issues:
            raise DecisionConflict({"message": "masih ada isian yang melanggar aturan", "issues": issues})
        before = rec["reviewed"] or model_data(rec, profile)
        detail |= {"changed": changed_paths(before, reviewed), "accepted_issues": [i["path"] for i in issues]}
    elif note is None:
        raise InvalidDecision("tulis alasan foto ulang")

    done = await reviews.save_decision(
        pool, rec["page_id"], version=version, status="approved" if decision == "approve" else "rephoto",
        reviewed=reviewed, note=note, username=user["username"], action=decision, detail=detail)
    if done is None:
        latest = await pages.get_page(pool, str(rec["page_id"]))
        what = f"direview oleh {latest['reviewed_by']}" if latest["reviewed_by"] else "diantrekan untuk dibaca ulang"
        raise DecisionConflict({"message": f"halaman ini baru saja {what}; muat ulang untuk melihat versinya",
                                "version": latest["review_version"]})
    return done
