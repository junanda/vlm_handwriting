"""Receiving one multipart photo, for the phone API and the dashboard."""

import hashlib
import os
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import HTTPException, UploadFile

from ..config import Settings
from ..services import intake

CHUNK = 1 << 20


@asynccontextmanager
async def _stored(s: Settings, file: UploadFile):
    """The photo as a temp file with its hash, removed afterwards unless it was moved.
    The size is capped while it streams, and the client filename is never used."""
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
        yield tmp, h.hexdigest()
    except intake.UnsupportedImage as e:
        raise HTTPException(415, str(e)) from None
    finally:
        tmp.unlink(missing_ok=True)


async def receive(s: Settings, pool, channel, file: UploadFile, profile: dict, page_id: str) -> tuple[dict, bool]:
    async with _stored(s, file) as (tmp, sha256):
        return await intake.accept(s, pool, channel, tmp, page_id=page_id, profile=profile, sha256=sha256)


async def receive_trial(s: Settings, file: UploadFile) -> Path:
    """A photo to try a document type on: kept apart from the pages, and removed by the retention job."""
    async with _stored(s, file) as (tmp, _):
        fmt = intake.image_format(tmp)
        s.trial_dir.mkdir(exist_ok=True)
        final = s.trial_dir / f"{uuid.uuid4()}.{intake.ALLOWED_FORMATS[fmt]}"
        os.replace(tmp, final)
        return final
