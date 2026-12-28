"""Page records in PostgreSQL: status the phone polls, idempotency, and the final envelope.

Status flow: queued -> processing -> done (gate green/yellow/red) | failed (gate red).
The queue only carries page IDs; this table is the source of truth for what happened to a page.
"""

from datetime import datetime, timedelta, timezone

from . import audit

QUEUED, PROCESSING, DONE, FAILED = "queued", "processing", "done", "failed"

PUBLIC_FIELDS = ("page_id", "profile", "priority", "status", "gate", "attempts", "error", "review_reasons",
                 "latency_s", "sha256", "created_at", "started_at", "finished_at", "review_status", "review_note",
                 "reviewed_at")


def public_view(row) -> dict:
    out = {}
    for k in PUBLIC_FIELDS:
        v = row[k]
        out[k] = v.isoformat(timespec="seconds") if isinstance(v, datetime) else str(v) if k == "page_id" else v
    return out


def sample_sql(alias: str = "p", param: str = "$2") -> str:
    """Green pages picked for the spot check: stable per page, about REVIEW_SAMPLE_PCT of them."""
    return f"get_byte(decode(md5({alias}.page_id::text), 'hex'), 0) < {param}"


async def insert_page(pool, *, page_id: str, profile: str, priority: str, sha256: str, path: str) -> tuple[str, bool]:
    """Record a new upload. Returns (page_id_to_report, is_new).

    The same page_id sent again (the phone retried after a lost reply) returns that page. The same
    file for the same profile under a new page_id returns the first page. Both cases are decided by
    the table's constraints, so concurrent retries cannot create two jobs.
    """
    row = await pool.fetchrow(
        """INSERT INTO pages (page_id, profile, priority, sha256, path) VALUES ($1, $2, $3, $4, $5)
           ON CONFLICT DO NOTHING RETURNING page_id""", page_id, profile, priority, sha256, path)
    if row:
        return page_id, True
    existing = await pool.fetchval(
        """SELECT page_id FROM pages WHERE page_id = $1 OR (profile = $2 AND sha256 = $3)
           ORDER BY (page_id = $1) DESC LIMIT 1""", page_id, profile, sha256)
    return str(existing), False


async def delete_page(pool, page_id: str) -> None:
    await pool.execute("DELETE FROM pages WHERE page_id = $1", page_id)


async def mark_enqueued(pool, page_id: str) -> None:
    await pool.execute("UPDATE pages SET enqueued_at = now() WHERE page_id = $1", page_id)


async def get_page(pool, page_id: str):
    return await pool.fetchrow("SELECT * FROM pages WHERE page_id = $1", page_id)


async def get_pages(pool, page_ids: list[str]) -> dict:
    rows = await pool.fetch("SELECT * FROM pages WHERE page_id = ANY($1::uuid[])", page_ids)
    return {str(r["page_id"]): r for r in rows}


async def claim(pool, page_id: str, redelivered: bool):
    """Mark a page as processing, or return None if another delivery already handled it.
    A redelivered message may take over a page left in 'processing' by a worker that died."""
    return await pool.fetchrow(
        """UPDATE pages SET status = 'processing', started_at = now(), attempts = attempts + 1, error = NULL
           WHERE page_id = $1 AND (status = 'queued' OR ($2 AND status = 'processing'))
           RETURNING *""", page_id, redelivered)


async def requeue(pool, page_id: str, error: str | None, error_count: int | None = None) -> None:
    await pool.execute(
        """UPDATE pages SET status = 'queued', error = $2, error_count = COALESCE($3, error_count)
           WHERE page_id = $1""", page_id, error, error_count)


async def finish(pool, page_id: str, *, status: str, gate: str, error: str | None = None,
                 review_reasons: list | None = None, latency_s: float | None = None, result: dict | None = None) -> None:
    await pool.execute(
        """UPDATE pages SET status = $2, gate = $3, error = $4, review_reasons = $5, latency_s = $6,
                            result = $7, finished_at = now()
           WHERE page_id = $1""",
        page_id, status, gate, error, review_reasons or [], latency_s, result)


async def unpublished(pool, older_than: timedelta) -> list:
    cutoff = datetime.now(timezone.utc) - older_than
    return await pool.fetch(
        """SELECT page_id, priority FROM pages
           WHERE enqueued_at IS NULL AND status = 'queued' AND created_at < $1
           ORDER BY created_at LIMIT 500""", cutoff)


async def count_by_status(pool) -> dict:
    rows = await pool.fetch("SELECT status, count(*) AS n FROM pages GROUP BY status")
    return {r["status"]: r["n"] for r in rows}


async def decided_photos(pool, below: int) -> list:
    """Pages that still have a photo and need no reviewer any more, oldest decision first."""
    return await pool.fetch(
        f"""SELECT p.page_id, p.profile, p.path, p.sha256, p.review_status, p.gate,
                   COALESCE(p.reviewed_at, p.finished_at) AS decided_at
            FROM pages p
            WHERE p.photo_deleted_at IS NULL AND p.status IN ('done', 'failed')
              AND (p.review_status IS NOT NULL
                   OR (p.status = 'done' AND p.gate = 'green' AND NOT {sample_sql("p", "$1")}))
            ORDER BY decided_at""", below)


async def record_photo_deleted(pool, page_id, *, actor: str, detail: dict) -> None:
    async with pool.acquire() as conn, conn.transaction():
        await conn.execute("UPDATE pages SET photo_deleted_at = now() WHERE page_id = $1", page_id)
        await audit.record(conn, actor, "photo_delete", page_id, detail)
