"""The real API and worker with a stand-in for the models, for the browser tests in web/dashboard/tests.

    uv run python -m tests.e2e_server 18200

Uses its own PostgreSQL schema, queue and upload folder, and removes them at the end. Photo brightness
decides the gate: dark -> yellow, light -> green; black fails until it is queued again. The configured model server does not answer; a second one on
the list (port + 1) offers two models, and `model-baru` reads one field differently.
"""

import asyncio
import dataclasses
import json
import sys
import tempfile
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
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
HEADER = {"tanggal": "2026-03-02", "lokasi_atau_unit": "Gardu 4", "petugas_piket": "Petugas A"}
ROWS = [{"jam": jam, "aktivitas_atau_temuan": what, "status": "Normal", "tindak_lanjut": None, "paraf": True, "field_flags": []}
        for jam, what in [("07:00", "Cek suhu trafo"), ("09:30", "Cek oli"), ("13:15", "Bersihkan panel")]]


# The second row does not add up: 4 x 85.000 is 340.000.
INVOICE = {"nomor_invoice": "INV-0012", "tanggal": "2026-12-29", "jatuh_tempo": None, "penjual": "Toko Contoh", "pembeli": None,
           "subtotal": 890000, "diskon": None, "ppn": None, "total": 890000}
INVOICE_ROWS = [{"nama_barang": what, "jumlah": n, "satuan": None, "harga_satuan": price, "total_baris": total, "field_flags": []}
                for what, n, price, total in [("Kertas A4", 10, 55000, 550000), ("Tinta printer", 4, 85000, 840000)]]

failures: dict[str, int] = {}


def read(path, profile, s, note):
    time.sleep(0.4)
    with Image.open(path) as img:
        shade = img.convert("L").getpixel((0, 0))
    if shade < 8 and failures.get(path, 0) < s.max_tries:
        failures[path] = failures.get(path, 0) + 1
        raise OSError("foto tidak bisa dibuka")
    note("read", 0.4)
    if profile["profile_name"] == "invoice":
        envelope = fake_envelope("red", reasons=["extracted_records[1].total_baris: 4 × 85.000 = 340.000, tetapi tertulis 840.000"])
        envelope["document_metadata"] |= {"document_type": "invoice", "page_number_detected": 1}
        return envelope | {"model": "model-tiruan", "pipeline": "pola1", "header_context": INVOICE,
                           "extracted_records": [dict(r) for r in INVOICE_ROWS]}
    dark = shade < 100
    envelope = fake_envelope("yellow", reasons=["extracted_records[1].jam: OCR ragu membaca '9'"]) if dark else fake_envelope()
    envelope["document_metadata"] |= {"document_type": "logbook_harian_teknisi", "page_number_detected": 7}
    rows = [dict(r) for r in ROWS]
    if s.vlm_model == "model-baru":
        rows[1]["aktivitas_atau_temuan"] = "Cek olie"
    return envelope | {"model": "model-tiruan", "pipeline": "pola1", "header_context": HEADER, "extracted_records": rows}


def find(path, profile, result, s):
    """Boxes as if the rows stand below each other. The date and the page's other values are 'not found'."""
    time.sleep(1)
    boxes = {"header_context.petugas_piket": [0.1, 0.1, 0.4, 0.15]}
    for i in range(len(result["extracted_records"])):
        y = 0.3 + i * 0.2
        boxes[f"extracted_records[{i}].jam"] = [0.1, y, 0.2, y + 0.05]
        boxes[f"extracted_records[{i}].aktivitas_atau_temuan"] = [0.3, y, 0.7, y + 0.05]
    return {"model": "model-tiruan", "asked": 12, "boxes": boxes}


class ModelServer(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps({"data": [{"id": "model-baru"}, {"id": "model-ocr"}]}).encode())

    def log_message(self, *a):
        pass


async def main(port: int) -> None:
    models = ThreadingHTTPServer(("127.0.0.1", port + 1), ModelServer)
    threading.Thread(target=models.serve_forever, daemon=True).start()
    tag = uuid.uuid4().hex[:8]
    schema, queue = f"e2e_{tag}", f"e2e.{tag}"
    admin = await asyncpg.connect(DB_URL)
    await admin.execute(f"CREATE SCHEMA {schema}")
    conn = await aio_pika.connect_robust(AMQP_URL)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            s = dataclasses.replace(get_settings(), database_url=DB_URL, amqp_url=AMQP_URL, queue_name=queue,
                                    retry_steps_s=(1, 2), upload_dir=Path(tmp), schedule_window="", api_token="",
                                    worker_max_jobs=2, review_sample_pct=0, vlm_base_url="http://127.0.0.1:9/v1",
                                    ocr_base_url="http://127.0.0.1:9/v1",
                                    model_servers=(f"http://127.0.0.1:{port + 1}/v1",))
            pool = await connect(DB_URL, s.schemas_dir, schema=schema, max_size=15)
            channel = await conn.channel(publisher_confirms=True)
            await users.add_user(pool, "kepala", PASSWORD, "admin", [])
            await users.add_user(pool, "rina", PASSWORD, "reviewer", ["logbook_operasional"])
            worker = Worker(s, pool, read, find=find, tick_s=0.5)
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
