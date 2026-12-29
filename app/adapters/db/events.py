"""Processing events (page_events) and worker heartbeats (worker_status)."""

import logging
from datetime import datetime, timedelta

from ...domain.events import INFO

log = logging.getLogger("ocr.events")


async def record(pool, page_id: str | None, profile: str | None, stage: str, *, level: str = INFO,
                 message: str = "", duration_s: float | None = None, attempt: int | None = None) -> None:
    """Never raises: a page must not fail because its event could not be written."""
    try:
        await pool.execute(
            """INSERT INTO page_events (page_id, profile, stage, level, message, duration_s, attempt)
               VALUES ($1, $2, $3, $4, $5, $6, $7)""", page_id, profile, stage, level, message, duration_s, attempt)
    except Exception:
        log.exception("event %s of page %s not recorded", stage, page_id)


def _view(r) -> dict:
    return {"id": r["id"], "at": r["at"].isoformat(timespec="milliseconds"),
            "page_id": str(r["page_id"]) if r["page_id"] else None, "profile": r["profile"], "stage": r["stage"],
            "level": r["level"], "message": r["message"], "duration_s": r["duration_s"], "attempt": r["attempt"]}


async def for_page(pool, page_id) -> list[dict]:
    return [_view(r) for r in await pool.fetch("SELECT * FROM page_events WHERE page_id = $1 ORDER BY id", page_id)]


async def search(pool, *, page_id: str | None = None, profile: str | None = None, stage: str | None = None,
                 levels: list[str] | None = None, since: datetime | None = None, until: datetime | None = None,
                 before_id: int | None = None, limit: int = 100) -> list[dict]:
    """Newest first. before_id continues after the last row of the previous call."""
    rows = await pool.fetch(
        """SELECT * FROM page_events
           WHERE ($1::uuid IS NULL OR page_id = $1) AND ($2::text IS NULL OR profile = $2)
             AND ($3::text IS NULL OR stage = $3) AND ($4::text[] IS NULL OR level = ANY($4))
             AND ($5::timestamptz IS NULL OR at >= $5) AND ($6::timestamptz IS NULL OR at < $6)
             AND ($7::bigint IS NULL OR id < $7)
           ORDER BY id DESC LIMIT $8""", page_id, profile, stage, levels, since, until, before_id, limit)
    return [_view(r) for r in rows]


async def purge(pool, days: float) -> int:
    done = await pool.execute("DELETE FROM page_events WHERE at < now() - $1::interval", timedelta(days=days))
    return int(done.split()[-1])


async def heartbeat(pool, worker_id: str, page_ids: list[str], config: dict) -> None:
    await pool.execute(
        """INSERT INTO worker_status (worker_id, pages, config) VALUES ($1, $2, $3)
           ON CONFLICT (worker_id) DO UPDATE SET seen_at = now(), pages = $2, config = $3""",
        worker_id, page_ids, config)
    await pool.execute("DELETE FROM worker_status WHERE seen_at < now() - interval '1 day'")


async def worker_stopped(pool, worker_id: str) -> None:
    await pool.execute("DELETE FROM worker_status WHERE worker_id = $1", worker_id)


async def workers(pool, alive_s: float) -> list[dict]:
    """The age is computed in PostgreSQL, so a different clock on the API host does not matter."""
    rows = await pool.fetch(
        """SELECT *, extract(epoch FROM now() - seen_at)::float8 AS age_s FROM worker_status ORDER BY worker_id""")
    return [{"worker_id": r["worker_id"], "online": r["age_s"] <= alive_s, "seen_s_ago": round(r["age_s"], 1),
             "started_at": r["started_at"].isoformat(timespec="seconds"),
             "pages": [str(p) for p in r["pages"]], "config": r["config"]} for r in rows]
