"""Serves the built dashboard (web/dashboard/build) under /admin/. The server needs no Node.js: the build
is made elsewhere and copied over, so the API must also start without it."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException

HEADERS = {"X-Frame-Options": "DENY", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "same-origin"}


class Dashboard(StaticFiles):
    async def get_response(self, path: str, scope):
        try:
            res = await super().get_response(path, scope)
        except HTTPException as e:
            # /admin/unggah exists only in the browser: every route gets the same HTML shell.
            if e.status_code != 404 or path.startswith("_app/") or Path(path).suffix:
                raise
            res = await super().get_response("index.html", scope)
        res.headers.update(HEADERS)
        # Names under immutable/ contain a hash. The shell names those files, so it must be checked every time.
        res.headers["Cache-Control"] = ("public, max-age=31536000, immutable" if path.startswith("_app/immutable/")
                                        else "no-cache")
        return res


def mount(app: FastAPI, build: Path) -> None:
    if (build / "index.html").is_file():
        app.mount("/admin", Dashboard(directory=build, html=True), name="dashboard")
        return

    @app.get("/admin", include_in_schema=False)
    @app.get("/admin/{path:path}", include_in_schema=False)
    async def missing(path: str = ""):
        return PlainTextResponse("Dashboard belum dipasang. Lihat bagian Dashboard di README.md.", 503)
