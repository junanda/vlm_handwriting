"""Page records in PostgreSQL: status the phone polls, idempotency, and the final envelope.

Status flow: queued -> processing -> done (gate green/yellow/red) | failed (gate red).
The queue only carries page IDs; this table is the source of truth for what happened to a page.
"""

import json
from datetime import datetime, timedelta, timezone

import asyncpg

QUEUED, PROCESSING, DONE, FAILED = "queued", "processing", "done", "failed"

SCHEMA = """
CREATE TABLE IF NOT EXISTS pages (
    page_id        uuid PRIMARY KEY,
    profile        text NOT NULL,
    priority       text NOT NULL,
    sha256         text NOT NULL,
    path           text NOT NULL,
    status         text NOT NULL DEFAULT 'queued',
    gate           text,
    attempts       integer NOT NULL DEFAULT 0,
    error_count    integer NOT NULL DEFAULT 0,
    error          text,
    review_reasons jsonb NOT NULL DEFAULT '[]',
    latency_s      double precision,
    result         jsonb,
    created_at     timestamptz NOT NULL DEFAULT now(),
    enqueued_at    timestamptz,
    started_at     timestamptz,
    finished_at    timestamptz,
    UNIQUE (profile, sha256)
);
-- Pages saved but never published (API crashed or broker down at upload time).
CREATE INDEX IF NOT EXISTS pages_unpublished ON pages (created_at) WHERE enqueued_at IS NULL;

-- Human review. The model output in `result` is never changed; the corrected data goes to `reviewed`,
-- so the pair is training data later.
ALTER TABLE pages ADD COLUMN IF NOT EXISTS review_status text;   -- NULL, 'approved' or 'rephoto'
ALTER TABLE pages ADD COLUMN IF NOT EXISTS reviewed jsonb;
ALTER TABLE pages ADD COLUMN IF NOT EXISTS reviewed_by text;
ALTER TABLE pages ADD COLUMN IF NOT EXISTS reviewed_at timestamptz;
ALTER TABLE pages ADD COLUMN IF NOT EXISTS review_note text;
ALTER TABLE pages ADD COLUMN IF NOT EXISTS review_version integer NOT NULL DEFAULT 0;  -- optimistic lock
-- Set by the retention job (app/retention.py) when the photo file is removed; the row stays.
ALTER TABLE pages ADD COLUMN IF NOT EXISTS photo_deleted_at timestamptz;
CREATE INDEX IF NOT EXISTS pages_review_todo ON pages (created_at) WHERE review_status IS NULL AND status IN ('done', 'failed');

CREATE TABLE IF NOT EXISTS users (
    username      text PRIMARY KEY,
    password_hash text NOT NULL,
    role          text NOT NULL DEFAULT 'reviewer',   -- 'reviewer' (own projects) or 'admin' (all)
    projects      text[] NOT NULL DEFAULT '{}',       -- profile names a reviewer may open
    active        boolean NOT NULL DEFAULT true,
    created_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash text PRIMARY KEY,
    username   text NOT NULL REFERENCES users ON DELETE CASCADE,
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL
);

-- Append-only: each row carries the hash of the previous one (app/audit.py), and a trigger blocks
-- UPDATE and DELETE.
CREATE TABLE IF NOT EXISTS audit_log (
    id        bigserial PRIMARY KEY,
    at        timestamptz NOT NULL,
    actor     text NOT NULL,
    action    text NOT NULL,
    page_id   uuid,
    detail    jsonb NOT NULL DEFAULT '{}',
    prev_hash text NOT NULL,
    hash      text NOT NULL
);
CREATE INDEX IF NOT EXISTS audit_log_page ON audit_log (page_id, id);
CREATE INDEX IF NOT EXISTS audit_log_actor ON audit_log (actor, action, at);
CREATE OR REPLACE FUNCTION audit_log_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION 'audit_log is append-only'; END $$;
CREATE OR REPLACE TRIGGER audit_log_append_only BEFORE UPDATE OR DELETE ON audit_log
    FOR EACH ROW EXECUTE FUNCTION audit_log_append_only();
"""

PUBLIC_FIELDS = ("page_id", "profile", "priority", "status", "gate", "attempts", "error", "review_reasons",
                 "latency_s", "sha256", "created_at", "started_at", "finished_at", "review_status", "review_note",
                 "reviewed_at")


async def _init_conn(conn: asyncpg.Connection) -> None:
    await conn.set_type_codec("jsonb", encoder=json.dumps, decoder=json.loads, schema="pg_catalog")


async def connect(dsn: str, schema: str | None = None, min_size: int = 1, max_size: int = 5) -> asyncpg.Pool:
    settings = {"search_path": schema} if schema else None
    pool = await asyncpg.create_pool(dsn, min_size=min_size, max_size=max_size, init=_init_conn,
                                     server_settings=settings)
    async with pool.acquire() as conn, conn.transaction():
        # API and worker start together; concurrent CREATE OR REPLACE FUNCTION would collide.
        await conn.execute("SELECT pg_advisory_xact_lock(4711)")
        await conn.execute(SCHEMA)
    return pool


def public_view(row) -> dict:
    out = {}
    for k in PUBLIC_FIELDS:
        v = row[k]
        out[k] = v.isoformat(timespec="seconds") if isinstance(v, datetime) else str(v) if k == "page_id" else v
    return out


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
