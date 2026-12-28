"""The login session shared by the review and dashboard APIs."""

from fastapi import Depends, HTTPException, Request

from ..adapters.db import users

COOKIE = "ocr_review"


def current_user(db):
    async def user(request: Request, pool=Depends(db)):
        found = await users.session_user(pool, request.cookies.get(COOKIE))
        if found is None:
            raise HTTPException(401, "belum masuk")
        return found
    return user


def admin_only(user_dependency):
    async def admin(user=Depends(user_dependency)):
        if user["role"] != "admin":
            raise HTTPException(403, "hanya untuk admin")
        return user
    return admin


def json_only(request: Request) -> None:
    # With SameSite=Strict this blocks cross-site form posts; JSON needs a CORS preflight we never allow.
    if not request.headers.get("content-type", "").startswith("application/json"):
        raise HTTPException(415, "pakai application/json")
