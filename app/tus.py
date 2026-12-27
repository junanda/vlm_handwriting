"""Resumable upload with the tus 1.0.0 protocol (core, creation, termination).

The upload ID is the page UUID made on the phone, so creating the same page twice resumes the first
upload instead of starting a second one. When the last byte arrives the file goes through the same
intake step as a multipart upload. Responses add two headers the protocol leaves open:
X-Page-Id (the page that owns the photo; another page when the same photo was sent before) and
X-Page-Duplicate. HEAD returns them too, so a phone that lost the final reply still learns the result.

    OPTIONS /v1/tus             capabilities, no auth
    POST    /v1/tus             Upload-Length, Upload-Metadata: profile, page_id
    HEAD    /v1/tus/{page_id}   Upload-Offset to resume from
    PATCH   /v1/tus/{page_id}   application/offset+octet-stream from Upload-Offset;
                                an empty PATCH at the end retries a failed intake
    DELETE  /v1/tus/{page_id}   drop an unfinished upload

Partial files live in UPLOAD_DIR/.tus and are removed after TUS_EXPIRE_H.
"""

import asyncio
import base64
import binascii
import fcntl
import hashlib
import json
import time
import uuid
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from starlette.requests import ClientDisconnect

from . import intake, store
from .config import Settings
from .schema_registry import load_profiles

VERSION = "1.0.0"
BASE = {"Tus-Resumable": VERSION, "Cache-Control": "no-store"}
OFFSET_TYPE = "application/offset+octet-stream"


def parse_metadata(header: str) -> dict[str, str]:
    out = {}
    for pair in filter(None, (p.strip() for p in header.split(","))):
        key, _, value = pair.partition(" ")
        try:
            out[key] = base64.b64decode(value, validate=True).decode() if value else ""
        except (binascii.Error, UnicodeDecodeError):
            raise HTTPException(400, f"Upload-Metadata {key} bukan base64") from None
    return out


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


class Uploads:
    def __init__(self, s: Settings):
        self.s = s
        self.dir = s.upload_dir / ".tus"

    def part(self, pid: str) -> Path:
        return self.dir / f"{pid}.part"

    def info_path(self, pid: str) -> Path:
        return self.dir / f"{pid}.json"

    def info(self, pid: str) -> dict | None:
        try:
            return json.loads(self.info_path(pid).read_text())
        except FileNotFoundError:
            return None

    def save(self, pid: str, info: dict) -> None:
        tmp = self.info_path(pid).with_suffix(".json.tmp")
        tmp.write_text(json.dumps(info))
        tmp.replace(self.info_path(pid))

    def offset(self, pid: str, info: dict) -> int:
        if info.get("page_id"):
            return info["length"]
        try:
            return self.part(pid).stat().st_size
        except FileNotFoundError:
            return 0

    def remove(self, pid: str) -> None:
        self.part(pid).unlink(missing_ok=True)
        self.info_path(pid).unlink(missing_ok=True)

    def expire(self) -> None:
        cutoff = time.time() - self.s.tus_expire_h * 3600
        for p in self.dir.glob("*.json"):
            try:
                if json.loads(p.read_text())["created"] < cutoff:
                    self.remove(p.stem)
            except (OSError, ValueError, KeyError):
                continue


def _headers(info: dict, offset: int) -> dict:
    h = BASE | {"Upload-Offset": str(offset), "Upload-Length": str(info["length"])}
    if info.get("page_id"):
        h |= {"X-Page-Id": info["page_id"], "X-Page-Duplicate": "1" if info["duplicate"] else "0"}
    return h


def add_routes(app: FastAPI, s: Settings, auth, db, mq) -> None:
    up = Uploads(s)
    limit = int(s.max_upload_mb * (1 << 20))

    def page_id(value: str) -> str:
        try:
            return str(uuid.UUID(value))
        except (ValueError, AttributeError, TypeError):
            raise HTTPException(404, "upload tidak ditemukan") from None

    def check_version(request: Request) -> None:
        if request.headers.get("tus-resumable") != VERSION:
            raise HTTPException(412, "Tus-Resumable 1.0.0 wajib", headers={"Tus-Version": VERSION})

    guard = [Depends(check_version), Depends(auth)]

    @app.options("/v1/tus")
    @app.options("/v1/tus/{_pid}")
    async def tus_options(_pid: str = ""):
        return Response(status_code=204, headers=BASE | {
            "Tus-Version": VERSION, "Tus-Extension": "creation,termination", "Tus-Max-Size": str(limit)})

    @app.post("/v1/tus", dependencies=guard)
    async def tus_create(request: Request, pool=Depends(db)):
        try:
            length = int(request.headers["upload-length"])
        except (KeyError, ValueError):
            raise HTTPException(400, "Upload-Length wajib (angka)") from None
        if length <= 0:
            raise HTTPException(400, "Upload-Length harus lebih dari 0")
        if length > limit:
            raise HTTPException(413, f"file lebih dari {s.max_upload_mb:g} MB", headers=BASE)
        meta = parse_metadata(request.headers.get("upload-metadata", ""))
        profiles = load_profiles(s.schemas_dir)
        if meta.get("profile") not in profiles:
            raise HTTPException(422, f"profil tidak dikenal: {meta.get('profile')}. Tersedia: {sorted(profiles)}")
        try:
            pid = str(uuid.UUID(meta["page_id"])) if meta.get("page_id") else str(uuid.uuid4())
        except ValueError:
            raise HTTPException(422, "page_id harus UUID") from None

        up.dir.mkdir(parents=True, exist_ok=True)
        up.expire()
        location = {"Location": f"/v1/tus/{pid}"}
        info = up.info(pid)
        if info is not None:
            if info["length"] != length or info["profile"] != meta["profile"]:
                raise HTTPException(409, "page_id ini sudah dipakai untuk file lain", headers=BASE)
            return Response(status_code=201, headers=_headers(info, up.offset(pid, info)) | location)
        info = {"length": length, "profile": meta["profile"], "created": time.time()}
        if (rec := await store.get_page(pool, pid)) is not None:
            # Sent earlier as a plain multipart upload.
            info |= {"page_id": str(rec["page_id"]), "duplicate": True}
        up.save(pid, info)
        return Response(status_code=201, headers=_headers(info, up.offset(pid, info)) | location)

    @app.head("/v1/tus/{pid}", dependencies=guard)
    async def tus_head(pid: str):
        pid = page_id(pid)
        if (info := up.info(pid)) is None:
            return Response(status_code=404, headers=BASE)
        return Response(status_code=200, headers=_headers(info, up.offset(pid, info)))

    @app.patch("/v1/tus/{pid}", dependencies=guard)
    async def tus_patch(pid: str, request: Request, pool=Depends(db), ch=Depends(mq)):
        pid = page_id(pid)
        if request.headers.get("content-type") != OFFSET_TYPE:
            raise HTTPException(415, f"Content-Type harus {OFFSET_TYPE}", headers=BASE)
        if (info := up.info(pid)) is None:
            raise HTTPException(404, "upload tidak ditemukan", headers=BASE)
        try:
            claimed = int(request.headers["upload-offset"])
        except (KeyError, ValueError):
            raise HTTPException(400, "Upload-Offset wajib (angka)", headers=BASE) from None
        was_done = bool(info.get("page_id"))
        if not was_done:
            # The lock is held until intake is done, so two final PATCHes cannot both run it.
            with open(up.part(pid), "ab") as f:
                try:
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    raise HTTPException(423, "upload ini sedang dikirim oleh koneksi lain", headers=BASE) from None
                info = up.info(pid) or info
                was_done = bool(info.get("page_id"))
                if not was_done:
                    info = await _write_and_finish(pid, info, claimed, f, request, pool, ch)
        offset = up.offset(pid, info)
        if was_done and claimed != info["length"]:
            raise HTTPException(409, "upload sudah selesai", headers=_headers(info, offset))
        return Response(status_code=204, headers=_headers(info, offset))

    async def _write_and_finish(pid, info, claimed, f, request, pool, ch) -> dict:
        offset = f.tell()
        if claimed != offset:
            raise HTTPException(409, "Upload-Offset tidak cocok", headers=_headers(info, offset))
        try:
            async for chunk in request.stream():
                if offset + len(chunk) > info["length"]:
                    f.truncate(claimed)
                    raise HTTPException(413, "data melebihi Upload-Length", headers=_headers(info, claimed))
                f.write(chunk)
                offset += len(chunk)
        except ClientDisconnect:
            pass  # keep what arrived; the phone resumes from here
        f.flush()
        if offset < info["length"]:
            return info

        part = up.part(pid)
        sha = await asyncio.to_thread(_sha256, part)
        try:
            view, is_new = await intake.accept(s, pool, ch, part, page_id=pid,
                                               profile=load_profiles(s.schemas_dir)[info["profile"]], sha256=sha)
        except HTTPException as e:
            if e.status_code == 415:
                up.remove(pid)  # the file will never become valid; the phone has to take a new photo
            raise HTTPException(e.status_code, e.detail, headers=BASE) from None
        part.unlink(missing_ok=True)
        info = info | {"page_id": view["page_id"], "duplicate": not is_new}
        up.save(pid, info)
        return info

    @app.delete("/v1/tus/{pid}", dependencies=guard)
    async def tus_delete(pid: str):
        pid = page_id(pid)
        if up.info(pid) is None:
            return Response(status_code=404, headers=BASE)
        up.remove(pid)
        return Response(status_code=204, headers=BASE)
