"""PostgreSQL connection pool and the tables, created on first connect."""

import json
from pathlib import Path

import asyncpg

from . import document_types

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
-- Set by the retention job (app/services/retention.py) when the photo file is removed; the row stays.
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

-- Processing events for the dashboard. They hold no page content and are purged by the retention job.
CREATE TABLE IF NOT EXISTS page_events (
    id         bigserial PRIMARY KEY,
    at         timestamptz NOT NULL DEFAULT clock_timestamp(),
    page_id    uuid,
    profile    text,
    stage      text NOT NULL,
    level      text NOT NULL DEFAULT 'info',
    message    text NOT NULL DEFAULT '',
    duration_s double precision,
    attempt    integer
);
CREATE INDEX IF NOT EXISTS page_events_page ON page_events (page_id, id);
CREATE INDEX IF NOT EXISTS page_events_at ON page_events (at);
CREATE INDEX IF NOT EXISTS page_events_problems ON page_events (id) WHERE level <> 'info';
CREATE INDEX IF NOT EXISTS pages_created ON pages (created_at DESC);

CREATE TABLE IF NOT EXISTS worker_status (
    worker_id  text PRIMARY KEY,
    started_at timestamptz NOT NULL DEFAULT now(),
    seen_at    timestamptz NOT NULL DEFAULT now(),
    pages      uuid[] NOT NULL DEFAULT '{}',
    config     jsonb NOT NULL DEFAULT '{}'
);

-- Model settings chosen in the dashboard. Every change is a new row; '{}' follows the environment.
CREATE TABLE IF NOT EXISTS model_config (
    version       integer PRIMARY KEY,
    created_at    timestamptz NOT NULL DEFAULT now(),
    created_by    text NOT NULL,
    settings      jsonb NOT NULL,
    changes       jsonb NOT NULL,                     -- name -> [old, new], against what was in effect then
    restored_from integer                             -- 0: back to the environment
);
CREATE OR REPLACE FUNCTION model_config_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION 'model_config is append-only'; END $$;
CREATE OR REPLACE TRIGGER model_config_append_only BEFORE UPDATE OR DELETE ON model_config
    FOR EACH ROW EXECUTE FUNCTION model_config_append_only();
-- The version a page was last read with; 0 is the environment, NULL is not read yet or from before this column.
ALTER TABLE pages ADD COLUMN IF NOT EXISTS config_version integer;

-- Average confidence of the words OCR read, 0 to 1. NULL without an OCR step (Pola 1) or from before this column.
ALTER TABLE pages ADD COLUMN IF NOT EXISTS ocr_confidence double precision;

-- Where each field stands on the photo: {"model", "asked", "boxes": {path: [x1, y1, x2, y2]}}, 0 to 1 on the upright
-- photo. Written after `result`: at once for yellow and red pages, for the others when the queue is empty.
ALTER TABLE pages ADD COLUMN IF NOT EXISTS locations jsonb;
ALTER TABLE pages ADD COLUMN IF NOT EXISTS locate_tries integer NOT NULL DEFAULT 0;
ALTER TABLE pages ADD COLUMN IF NOT EXISTS locate_at timestamptz;   -- last try; keeps two workers off one page
CREATE INDEX IF NOT EXISTS pages_unlocated ON pages (created_at DESC) WHERE locations IS NULL AND status = 'done';

-- Last time someone sent the page back to the queue; the wait for a model server that is down counts from here.
ALTER TABLE pages ADD COLUMN IF NOT EXISTS requeued_at timestamptz;

-- Document types: which fields a page has and how they are checked. Every change is a new row, the newest counts.
CREATE TABLE IF NOT EXISTS document_types (
    name       text NOT NULL,                         -- same as pages.profile
    version    integer NOT NULL,
    definition jsonb NOT NULL,                        -- see app/domain/document_type.py
    active     boolean NOT NULL DEFAULT true,         -- false: archived, no new pages
    created_by text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (name, version)
);
CREATE OR REPLACE FUNCTION document_types_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION 'document_types is append-only'; END $$;
CREATE OR REPLACE TRIGGER document_types_append_only BEFORE UPDATE OR DELETE ON document_types
    FOR EACH ROW EXECUTE FUNCTION document_types_append_only();
-- The version a page was last read with. NULL is not read yet, or read before this column: then version 1.
ALTER TABLE pages ADD COLUMN IF NOT EXISTS profile_version integer;

-- One stored page read with other settings, to compare. Purged by the retention job.
CREATE TABLE IF NOT EXISTS config_tests (
    test_id     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    page_id     uuid NOT NULL,
    settings    jsonb NOT NULL,
    status      text NOT NULL DEFAULT 'queued',       -- 'queued', 'running', 'done' or 'failed'
    result      jsonb,
    error       text,
    created_by  text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now(),
    started_at  timestamptz,
    finished_at timestamptz
);
-- At most one unfinished test at a time.
CREATE UNIQUE INDEX IF NOT EXISTS config_tests_one ON config_tests ((true)) WHERE status IN ('queued', 'running');
-- Or a photo of its own, read with a document type that is not saved: these three are set and page_id is empty.
ALTER TABLE config_tests ALTER COLUMN page_id DROP NOT NULL;
ALTER TABLE config_tests ADD COLUMN IF NOT EXISTS type_name text;
ALTER TABLE config_tests ADD COLUMN IF NOT EXISTS definition jsonb;
ALTER TABLE config_tests ADD COLUMN IF NOT EXISTS path text;

-- Tells listening API processes (adapters/db/feed.py) that a page changed. IDs and status only.
CREATE OR REPLACE FUNCTION pages_notify() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    PERFORM pg_notify('ocr_pages_' || TG_TABLE_SCHEMA, json_build_object(
        'page_id', NEW.page_id, 'profile', NEW.profile, 'status', NEW.status, 'gate', NEW.gate,
        'review_status', NEW.review_status,
        'located', TG_OP = 'UPDATE' AND NEW.locations IS DISTINCT FROM OLD.locations)::text);
    RETURN NULL;
END $$;
CREATE OR REPLACE TRIGGER pages_notify AFTER INSERT OR UPDATE OF status, gate, review_status, locations ON pages
    FOR EACH ROW EXECUTE FUNCTION pages_notify();
"""


async def _init_conn(conn: asyncpg.Connection) -> None:
    await conn.set_type_codec("jsonb", encoder=json.dumps, decoder=json.loads, schema="pg_catalog")


async def connect(dsn: str, schemas_dir: Path, schema: str | None = None, min_size: int = 1,
                  max_size: int = 5) -> asyncpg.Pool:
    """schemas_dir holds the document types a new database starts with."""
    settings = {"search_path": schema} if schema else None
    pool = await asyncpg.create_pool(dsn, min_size=min_size, max_size=max_size, init=_init_conn,
                                     server_settings=settings)
    async with pool.acquire() as conn, conn.transaction():
        # API and worker start together; concurrent CREATE OR REPLACE FUNCTION would collide.
        await conn.execute("SELECT pg_advisory_xact_lock(4711)")
        await conn.execute(SCHEMA)
        await document_types.seed(conn, schemas_dir)
    return pool
