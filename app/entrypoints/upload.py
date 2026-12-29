"""Receiving one multipart photo, for the phone API and the dashboard."""

import hashlib
import uuid

from fastapi import HTTPException, UploadFile

from ..config import Settings
from ..services import intake

CHUNK = 1 << 20


async def receive(s: Settings, pool, channel, file: UploadFile, profile: dict, page_id: str) -> tuple[dict, bool]:
    """Stream to a temp file with a size cap, hashing as we go. The client filename is never used."""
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
        return await intake.accept(s, pool, channel, tmp, page_id=page_id, profile=profile, sha256=h.hexdigest())
    except intake.UnsupportedImage as e:
        raise HTTPException(415, str(e)) from None
    finally:
        tmp.unlink(missing_ok=True)
