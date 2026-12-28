"""The real API and worker with a stand-in for the models, for the browser tests in web/dashboard/tests.

    uv run python -m tests.e2e_server 18200

Uses its own PostgreSQL schema, queue and upload folder, and removes them at the end. Photo brightness
decides the gate: dark -> yellow, light -> green.
"""

import asyncio
import dataclasses
import sys
import tempfile
import time
import uuid
from pathlib import Path

import aio_pika
import asyncpg
import uvicorn
from PIL import Image

from app.adapters import broker
from app.adapters.db import users
from app.adapters.db.connection import connect
from app.config import get_settings
from app.entrypoints.api import create_app
from app.entrypoints.worker import Worker

from .conftest import AMQP_URL, DB_URL, fake_envelope

PASSWORD = "kata-sandi-e2e"


def read(path, profile, s, note):
    time.sleep(0.4)
    note("read", 0.4)
    with Image.open(path) as img:
        dark = img.convert("L").getpixel((0, 0)) < 100
    return fake_envelope("yellow", reasons=["header_context.nama: ragu"]) if dark else fake_envelope()


async def main(port: int) -> None:
    tag = uuid.uuid4().hex[:8]
    schema, queue = f"e2e_{tag}", f"e2e.{tag}"
    admin = await asyncpg.connect(DB_URL)
    await admin.execute(f"CREATE SCHEMA {schema}")
    conn = await aio_pika.connect_robust(AMQP_URL)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            s = dataclasses.replace(get_settings(), database_url=DB_URL, amqp_url=AMQP_URL, queue_name=queue,
                                    retry_steps_s=(1, 2), upload_dir=Path(tmp), schedule_window="", api_token="",
                                    worker_max_jobs=2, review_sample_pct=0, vlm_base_url="http://127.0.0.1:9/v1")
            pool = await connect(DB_URL, schema=schema, max_size=15)
            channel = await conn.channel(publisher_confirms=True)
            await users.add_user(pool, "kepala", PASSWORD, "admin", [])
            await users.add_user(pool, "rina", PASSWORD, "reviewer", ["logbook_operasional"])
            worker = Worker(s, pool, read, tick_s=0.5)
            running = asyncio.create_task(worker.run())
            server = uvicorn.Server(uvicorn.Config(create_app(s, pool=pool, channel=channel), port=port,
                                                   log_level="warning", timeout_graceful_shutdown=1))
            server.capture_signals = _no_reraise(server)
            await server.serve()
            worker.stop()
            await running
            await pool.close()
    finally:
        cleanup = await conn.channel()
        for name in [queue] + [broker.retry_queue_name(queue, d) for d in (1, 2)]:
            await cleanup.queue_delete(name)
        await conn.close()
        await admin.execute(f"DROP SCHEMA {schema} CASCADE")
        await admin.close()


def _no_reraise(server):
    """uvicorn raises SIGTERM again after serve(), which would skip the cleanup above."""
    import contextlib
    import signal

    @contextlib.contextmanager
    def capture():
        for sig in (signal.SIGINT, signal.SIGTERM):
            signal.signal(sig, lambda *_: setattr(server, "should_exit", True))
        yield
    return capture


if __name__ == "__main__":
    asyncio.run(main(int(sys.argv[1])))
