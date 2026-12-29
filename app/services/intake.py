"""Last step of every upload, multipart or tus: check the image, record the page, publish its ID."""

import logging
import os
from pathlib import Path

from PIL import Image, UnidentifiedImageError
from pillow_heif import register_heif_opener

from ..adapters import broker
from ..adapters.db import events, pages
from ..config import Settings
from ..domain.events import WARNING
from ..domain.jobs import priority_of

register_heif_opener()
ALLOWED_FORMATS = {"JPEG": "jpg", "PNG": "png", "HEIF": "heic", "WEBP": "webp"}
log = logging.getLogger("ocr.intake")


class UnsupportedImage(Exception):
    """The file is not a photo we can read; sending it again will not help. str() is the message to show."""


def image_format(path: Path) -> str:
    try:
        with Image.open(path) as img:
            fmt = img.format
            img.verify()
    except (UnidentifiedImageError, OSError, SyntaxError):
        raise UnsupportedImage("file bukan gambar yang bisa dibaca") from None
    if fmt not in ALLOWED_FORMATS:
        raise UnsupportedImage(f"format {fmt} tidak didukung; pakai JPEG, PNG, HEIC, atau WEBP")
    return fmt


async def enqueue(s: Settings, pool, channel, page_id: str, profile: str, priority: str, message: str = "") -> None:
    """Publish a stored page. If that fails the worker's sweep publishes it later."""
    # Noted before publishing: an idle worker starts the page before publish() returns.
    await events.record(pool, page_id, profile, "queued", message=message)
    try:
        await broker.publish(channel, s.queue_name, page_id, priority)
        await pages.mark_enqueued(pool, page_id)
    except Exception:
        log.exception("publish failed for %s; left for the worker sweep", page_id)
        await events.record(pool, page_id, profile, "retry", level=WARNING,
                            message="RabbitMQ tidak menerima; worker mengantrekan ulang")


async def accept(s: Settings, pool, channel, src: Path, *, page_id: str, profile: dict, sha256: str) -> tuple[dict, bool]:
    """Move a complete upload into place and queue it. Returns (public record, is_new).

    When the page or the same photo already exists, src is left where it is for the caller to remove.
    """
    fmt = image_format(src)
    final = s.upload_dir / f"{page_id}.{ALLOWED_FORMATS[fmt]}"
    prio = priority_of(profile)
    reported, is_new = await pages.insert_page(pool, page_id=page_id, profile=profile["profile_name"],
                                               priority=prio, sha256=sha256, path=str(final))
    if not is_new:
        return pages.public_view(await pages.get_page(pool, reported)), False
    try:
        os.replace(src, final)
    except OSError:
        await pages.delete_page(pool, page_id)
        raise
    name = profile["profile_name"]
    await events.record(pool, page_id, name, "received")
    await enqueue(s, pool, channel, page_id, name, prio)
    return pages.public_view(await pages.get_page(pool, page_id)), True
