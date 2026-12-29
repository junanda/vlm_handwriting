"""Read pages again that ended without a result (PRD S7): the model server was down for too long, the page ran out of
time, or the photo gave an error. Pages with a result or a decision are never touched, so no data is lost."""

from ..adapters.db import pages
from ..config import Settings
from . import intake

BATCH = 500  # per request; the button can be pressed again


class NothingToRead(Exception):
    pass


async def requeue(s: Settings, pool, channel, username: str, page_ids: list[str] | None = None) -> dict:
    """These pages, or the oldest of all unread ones. Returns how many were queued and how many are left."""
    rows = await pages.reset_unread(pool, username, page_ids, BATCH)
    if not rows:
        raise NothingToRead("tidak ada halaman yang bisa diantrekan ulang; mungkin sudah diantrekan atau diputuskan orang lain")
    for r in rows:
        await intake.enqueue(s, pool, channel, str(r["page_id"]), r["profile"], r["priority"],
                             "diantrekan ulang dari dashboard")
    return {"queued": len(rows), "remaining": (await pages.unread(pool, limit=1))[1]}
