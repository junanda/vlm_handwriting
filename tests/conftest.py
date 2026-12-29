import dataclasses
import io
import os
import uuid

import aio_pika
import asyncpg
import httpx
import pytest
from PIL import Image

from app.adapters import broker
from app.adapters.db import pages
from app.adapters.db.connection import connect
from app.config import get_settings
from app.entrypoints.api import create_app

DB_URL = os.getenv("TEST_DATABASE_URL", "postgresql://ocr:ocr@127.0.0.1:5433/ocr")
AMQP_URL = os.getenv("TEST_AMQP_URL", "amqp://ocr:ocr@127.0.0.1:5673/")


@pytest.fixture
def settings(tmp_path):
    return dataclasses.replace(
        get_settings(),
        database_url=DB_URL,
        amqp_url=AMQP_URL,
        queue_name=f"test.{uuid.uuid4().hex[:8]}",
        retry_steps_s=(1, 2),
        upload_dir=tmp_path / "pages",
        worker_max_jobs=1,
        page_timeout_s=30,
        max_tries=3,
        schedule_window="",
        api_token="",
    )


@pytest.fixture
async def pool():
    """A fresh schema per test, dropped afterwards. Skips when the compose Postgres is not running."""
    schema = f"test_{uuid.uuid4().hex[:8]}"
    try:
        admin = await asyncpg.connect(DB_URL, timeout=3)
    except (OSError, asyncpg.PostgresError) as e:
        pytest.skip(f"PostgreSQL not available ({e}); run: docker compose -p ocr up -d")
    await admin.execute(f"CREATE SCHEMA {schema}")
    p = await connect(DB_URL, get_settings().schemas_dir, schema=schema)
    yield p
    await p.close()
    await admin.execute(f"DROP SCHEMA {schema} CASCADE")
    await admin.close()


@pytest.fixture
async def channel(settings):
    try:
        conn = await aio_pika.connect_robust(AMQP_URL, timeout=3)  # same channel type as the app
    except Exception as e:
        pytest.skip(f"RabbitMQ not available ({e}); run: docker compose -p ocr up -d")
    ch = await conn.channel(publisher_confirms=True)
    await broker.declare(ch, settings.queue_name, settings.retry_steps_s)
    yield ch
    cleanup = await conn.channel()
    for name in [settings.queue_name] + [broker.retry_queue_name(settings.queue_name, s) for s in settings.retry_steps_s]:
        await cleanup.queue_delete(name)
    await conn.close()


def jpeg_bytes(shade: int = 128) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 48), (shade, shade, shade)).save(buf, format="JPEG")
    return buf.getvalue()


def fake_envelope(gate: str = "green", retryable: bool = False, reasons: list | None = None) -> dict:
    return {
        "document_metadata": {"review_gate": gate, "review_reasons": reasons or [], "needs_human_review": gate != "green"},
        "quality": {"latency_s": 1.5, "retryable": retryable},
        "extracted_records": [],
    }


async def new_version(pool, name: str, **changes) -> int:
    """Save the newest definition of a document type again, with some keys changed."""
    return await pool.fetchval(
        """INSERT INTO document_types (name, version, definition, created_by)
           SELECT name, version + 1, definition || $2, 'test' FROM document_types
           WHERE name = $1 ORDER BY version DESC LIMIT 1 RETURNING version""", name, changes)


async def add_page(pool, page_id=None, profile="logbook_operasional", priority="normal", sha=None, path=None):
    pid = page_id or str(uuid.uuid4())
    await pages.insert_page(pool, page_id=pid, profile=profile, priority=priority,
                            sha256=sha or pid, path=path or f"/photos/{pid}.jpg")
    return pid


@pytest.fixture
def make_client(pool, channel):
    async def make(s):
        s.upload_dir.mkdir(parents=True, exist_ok=True)
        app = create_app(s, pool=pool, channel=channel)
        app.state.pool, app.state.channel = pool, channel  # ASGITransport skips the lifespan
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")

    return make


@pytest.fixture
async def client(make_client, settings):
    return await make_client(settings)
