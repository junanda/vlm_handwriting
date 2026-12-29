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


async def claim(pool, page_id: str, redelivered: bool, config_version: int | None = None):
    """Mark a page as processing, or return None if another delivery already handled it.
    A redelivered message may take over a page left in 'processing' by a worker that died."""
    return await pool.fetchrow(
        """UPDATE pages SET status = 'processing', started_at = now(), attempts = attempts + 1, error = NULL,
                            config_version = $3,
                            profile_version = (SELECT max(version) FROM document_types WHERE name = profile)
           WHERE page_id = $1 AND (status = 'queued' OR ($2 AND status = 'processing'))
           RETURNING *""", page_id, redelivered, config_version)


async def requeue(pool, page_id: str, error: str | None, error_count: int | None = None) -> None:
    await pool.execute(
        """UPDATE pages SET status = 'queued', error = $2, error_count = COALESCE($3, error_count)
           WHERE page_id = $1""", page_id, error, error_count)


async def finish(pool, page_id: str, *, status: str, gate: str, error: str | None = None,
                 review_reasons: list | None = None, latency_s: float | None = None, result: dict | None = None,
                 ocr_confidence: float | None = None) -> None:
    await pool.execute(
        """UPDATE pages SET status = $2, gate = $3, error = $4, review_reasons = $5, latency_s = $6,
                            result = $7, ocr_confidence = $8, finished_at = now()
           WHERE page_id = $1""",
        page_id, status, gate, error, review_reasons or [], latency_s, result, ocr_confidence)


async def claim_unlocated(pool, page_id: str | None = None):
    """Take a page whose fields still have to be found on its photo: this one, or the newest. None when there is
    none. After three tries, or while another worker may be busy with it, a page is left alone."""
    return await pool.fetchrow(
        """UPDATE pages SET locate_tries = locate_tries + 1, locate_at = now()
           WHERE page_id = (SELECT page_id FROM pages
                            WHERE status = 'done' AND result IS NOT NULL AND locations IS NULL
                              AND photo_deleted_at IS NULL AND locate_tries < 3
                              AND (locate_at IS NULL OR locate_at < now() - interval '10 minutes')
                              AND ($1::uuid IS NULL OR page_id = $1)
                            ORDER BY created_at DESC LIMIT 1 FOR UPDATE SKIP LOCKED)
           RETURNING *""", page_id)


async def forget_locate_try(pool, page_id) -> None:
    """The try ended for a reason that has nothing to do with the page."""
    await pool.execute("UPDATE pages SET locate_tries = GREATEST(0, locate_tries - 1) WHERE page_id = $1", page_id)


async def set_locations(pool, page_id: str, locations: dict) -> None:
    await pool.execute("UPDATE pages SET locations = $2 WHERE page_id = $1", page_id, locations)


UNREAD = """status IN ('done', 'failed') AND result IS NULL AND review_status IS NULL AND photo_deleted_at IS NULL"""


async def unread(pool, limit: int) -> tuple[list[dict], int]:
    """Pages that ended without a result and wait for a decision, newest first, and how many there are."""
    rows = await pool.fetch(f"""SELECT page_id, profile, error, attempts, finished_at FROM pages WHERE {UNREAD}
                                ORDER BY finished_at DESC, page_id LIMIT $1""", limit)
    return ([{"page_id": str(r["page_id"]), "profile": r["profile"], "error": r["error"], "attempts": r["attempts"],
              "finished_at": r["finished_at"].isoformat(timespec="seconds")} for r in rows],
            await pool.fetchval(f"SELECT count(*) FROM pages WHERE {UNREAD}"))


async def reset_unread(pool, username: str, page_ids: list[str] | None, limit: int) -> list:
    """Back to 'queued', with an audit entry per page. The higher review_version refuses a decision from a form that
    was opened before. `attempts` goes on counting, so the timeline tells the readings apart."""
    async with pool.acquire() as conn, conn.transaction():
        rows = await conn.fetch(
            f"""UPDATE pages SET status = 'queued', gate = NULL, error = NULL, error_count = 0, review_reasons = '[]',
                       latency_s = NULL, enqueued_at = NULL, finished_at = NULL, requeued_at = now(),
                       locate_tries = 0, locate_at = NULL, review_version = review_version + 1
                WHERE page_id IN (SELECT page_id FROM pages WHERE {UNREAD} AND ($1::uuid[] IS NULL OR page_id = ANY($1))
                                  ORDER BY created_at LIMIT $2 FOR UPDATE SKIP LOCKED)
                RETURNING page_id, profile, priority, attempts, created_at""", page_ids, limit)
        for r in rows:
            await audit.record(conn, username, "requeue", r["page_id"], {"attempts": r["attempts"]})
    return sorted(rows, key=lambda r: r["created_at"])


async def unpublished(pool, older_than: timedelta) -> list:
    cutoff = datetime.now(timezone.utc) - older_than
    return await pool.fetch(
        """SELECT page_id, profile, priority FROM pages
           WHERE enqueued_at IS NULL AND status = 'queued' AND COALESCE(requeued_at, created_at) < $1
           ORDER BY created_at LIMIT 500""", cutoff)


async def count_by_status(pool, profiles: list[str] | None = None) -> dict:
    rows = await pool.fetch("""SELECT status, count(*) AS n FROM pages
                               WHERE ($1::text[] IS NULL OR profile = ANY($1)) GROUP BY status""", profiles)
    return {r["status"]: r["n"] for r in rows}


async def count_by_gate(pool, profiles: list[str] | None = None) -> dict:
    rows = await pool.fetch("""SELECT gate, count(*) AS n FROM pages
                               WHERE gate IS NOT NULL AND ($1::text[] IS NULL OR profile = ANY($1))
                               GROUP BY gate""", profiles)
    return {"green": 0, "yellow": 0, "red": 0} | {r["gate"]: r["n"] for r in rows}


async def reading_activity(pool) -> tuple[int, int, float | None]:
    """Pages waiting, pages being read, and seconds since a page was last started or finished (or, when
    none ever was, since the oldest waiting page arrived)."""
    r = await pool.fetchrow(
        """SELECT count(*) FILTER (WHERE status = 'queued') AS queued,
                  count(*) FILTER (WHERE status = 'processing') AS processing,
                  extract(epoch FROM now() - GREATEST(max(started_at), max(finished_at),
                          min(created_at) FILTER (WHERE status = 'queued')))::float8 AS idle_s
           FROM pages""")
    return r["queued"], r["processing"], r["idle_s"]


async def in_progress(pool, profiles: list[str] | None = None) -> list[dict]:
    rows = await pool.fetch(
        """SELECT page_id, profile, attempts, started_at,
                  extract(epoch FROM now() - started_at)::float8 AS running_s,
                  (SELECT stage FROM page_events e WHERE e.page_id = pages.page_id ORDER BY id DESC LIMIT 1) AS stage
           FROM pages WHERE status = 'processing' AND ($1::text[] IS NULL OR profile = ANY($1))
           ORDER BY started_at LIMIT 100""", profiles)
    return [{"page_id": str(r["page_id"]), "profile": r["profile"], "attempts": r["attempts"],
             "started_at": r["started_at"].isoformat(timespec="seconds"), "running_s": round(r["running_s"], 1),
             "stage": r["stage"]}
            for r in rows]


MATCHES = """($1::text[] IS NULL OR profile = ANY($1)) AND ($2::text IS NULL OR status = $2)
             AND ($3::text IS NULL OR gate = $3) AND ($4::text IS NULL OR COALESCE(review_status, 'none') = $4)
             AND ($5::timestamptz IS NULL OR created_at >= $5) AND ($6::timestamptz IS NULL OR created_at < $6)"""


async def with_data(pool, *, profiles: list[str] | None, status: str | None, gate: str | None, review: str | None,
                    since: datetime | None, until: datetime | None, limit: int) -> list:
    """The pages that search() finds, oldest first, with what was read and what was corrected."""
    return await pool.fetch(
        f"""SELECT page_id, profile, profile_version, attempts, status, gate, created_at, review_status, reviewed_by,
                   reviewed_at, result, reviewed
            FROM pages WHERE {MATCHES} ORDER BY created_at, page_id LIMIT $7""",
        profiles, status, gate, review, since, until, limit)


async def search(pool, *, profiles: list[str] | None, status: str | None, gate: str | None, review: str | None,
                 since: datetime | None, until: datetime | None, limit: int, offset: int,
                 page_ids: list | None = None) -> tuple[list[dict], int]:
    """Pages of the given projects (None: all), newest first, and how many match in total.
    review: 'none' for pages nobody has decided on, or a review_status."""
    where = f"{MATCHES} AND ($7::uuid[] IS NULL OR page_id = ANY($7))"
    args = (profiles, status, gate, review, since, until, page_ids)
    rows = await pool.fetch(
        f"""SELECT page_id, profile, priority, status, gate, attempts, latency_s, created_at, started_at, finished_at,
                   review_status, reviewed_by, reviewed_at, photo_deleted_at,
                   jsonb_array_length(review_reasons) AS n_issues
            FROM pages WHERE {where} ORDER BY created_at DESC, page_id LIMIT $8 OFFSET $9""", *args, limit, offset)
    total = await pool.fetchval(f"SELECT count(*) FROM pages WHERE {where}", *args)
    return [{k: v.isoformat(timespec="seconds") if isinstance(v, datetime) else str(v) if k == "page_id" else v
             for k, v in r.items()} for r in rows], total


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
