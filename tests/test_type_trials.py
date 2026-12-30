"""Trying a document type on one photo before it is saved."""

import json
import os
import time
import uuid

from app.adapters.db import audit, document_types, events
from app.adapters.db import model_config as store
from app.entrypoints.worker import run_config_test
from app.services import retention

from .conftest import fake_envelope, jpeg_bytes, new_version
from .test_admin import HEADERS, admin, login, reviewer  # noqa: F401
from .test_document_types_api import INVOICE, changed, errors, f

URL = "/v1/admin/document-types/test"
READ = {"header_context": {"nomor_invoice": "A1", "total": 1500000}, "extracted_records": [{"nama_barang": "Kertas"}]}


def ask(client, definition=INVOICE, name=None, photo=None, headers=HEADERS):
    data = {"definition": definition if isinstance(definition, str) else json.dumps(definition)} | ({"name": name} if name else {})
    return client.post(URL, headers=headers, data=data, files={"file": ("a.jpg", photo or jpeg_bytes(), "image/jpeg")})


async def worker_online(pool):
    await events.heartbeat(pool, "w", [], {"config_version": 0})


def photos(s):
    return sorted(s.trial_dir.iterdir()) if s.trial_dir.is_dir() else []


async def test_a_photo_is_read_with_the_unsaved_type_and_nothing_else_changes(admin, pool, settings):  # noqa: F811
    await worker_online(pool)
    await store.add(pool, base=0, settings={"vlm_model": "dari-dashboard"}, changes={}, username="k", restored_from=None)
    r = await ask(admin)
    assert r.status_code == 202, r.text
    url = f"{URL}/{r.json()['test_id']}"
    assert (await admin.get(url)).json()["status"] == "queued"
    seen = []

    def process(path, profile, s, note):
        seen.append((path, profile, s.vlm_model))
        return fake_envelope("red", reasons=["header_context.total: tidak cocok"]) | READ

    await run_config_test(settings, pool, process, await store.claim_test(pool))
    (path, profile, model), = seen
    assert [str(p) for p in photos(settings)] == [path] and open(path, "rb").read() == jpeg_bytes()
    assert (profile["profile_name"], profile["writing"], len(profile["checks"]), model) == ("invoice", "cetak", 2, "dari-dashboard")
    t = (await admin.get(url)).json()
    assert (t["status"], t["result"]["gate"], t["result"]["latency_s"]) == ("done", "red", 1.5)
    assert t["result"]["data"]["header_context"]["total"] == 1500000
    assert t["result"]["issues"] == [{"path": "header_context.total", "message": "tidak cocok"}]
    assert t["profile"]["labels"]["header_context.total"] == "Total" and "header_context.total" in t["profile"]["money_fields"]

    assert "invoice" not in await document_types.latest(pool)
    assert await pool.fetchval("SELECT count(*) FROM pages") == 0
    rows, _ = await audit.search(pool, actor="kepala")
    assert (rows[0]["action"], rows[0]["detail"]) == ("document_type_test", {"type": "invoice"})
    assert (await admin.get(f"/v1/admin/config/test/{r.json()['test_id']}")).status_code == 404  # the other kind of trial


async def test_a_saved_type_keeps_its_own_options_and_keys(admin, pool):  # noqa: F811
    await worker_online(pool)
    await new_version(pool, "logbook_operasional", pipeline="pola1")
    d = (await admin.get("/v1/admin/document-types/logbook_operasional")).json()["definition"]
    d["rows"] = [x for x in d["rows"] if x["key"] != "jam"] + [f("Jam", "angka")]
    assert (await ask(admin, d, "logbook_operasional")).status_code == 202
    t = await store.claim_test(pool)
    assert t["definition"]["pipeline"] == "pola1" and t["definition"]["rows"][-1]["key"] == "jam_2"
    assert (await document_types.latest(pool))["logbook_operasional"]["version"] == 2


async def test_refused_trials_leave_no_photo(admin, pool, settings):  # noqa: F811
    r = await ask(admin)
    assert r.status_code == 409 and "tidak ada worker" in r.json()["detail"]
    await worker_online(pool)
    assert await errors(await ask(admin, changed(INVOICE, title="", head=[f("")], checks=[]))) == [("head[0].label", "Isi nama isian.")]
    assert (await ask(admin, "{")).status_code == 422
    assert (await ask(admin, name="tidak_ada")).status_code == 404
    assert (await ask(admin, photo=b"%PDF-1.4")).status_code == 415
    assert (await ask(admin, headers={})).status_code == 403
    assert (await admin.get(f"{URL}/{uuid.uuid4()}")).status_code == 404
    assert photos(settings) == []

    assert (await ask(admin, changed(INVOICE, title=""))).status_code == 202  # a name is needed only to save
    r = await ask(admin)
    assert (r.status_code, r.json()["detail"]) == (409, "uji lain masih berjalan; tunggu sampai selesai")
    assert len(photos(settings)) == 1 and not list(settings.upload_dir.glob(".tmp-*"))


async def test_admins_only(client, reviewer):  # noqa: F811
    assert (await ask(reviewer)).status_code == 403
    assert (await reviewer.get(f"{URL}/{uuid.uuid4()}")).status_code == 403
    client.cookies.clear()
    assert (await ask(client)).status_code == 401


async def test_photo_and_result_go_after_a_week(admin, pool, settings):  # noqa: F811
    await worker_online(pool)
    test_id = (await ask(admin)).json()["test_id"]
    (photo,) = photos(settings)
    lost, outside = settings.trial_dir / "yatim.jpg", settings.upload_dir / "halaman.jpg"
    for p in (lost, outside):
        p.write_bytes(b"x")
    assert (await retention.run(pool, settings)).trial_photos == 0 and photo.exists() and lost.exists()

    week = time.time() - 8 * 86400
    os.utime(lost, (week, week))  # its row was never written
    await pool.execute("UPDATE config_tests SET created_at = now() - interval '8 days'")
    await retention.run(pool, settings, dry_run=True)
    assert photo.exists()
    assert (await retention.run(pool, settings)).trial_photos == 2
    assert photos(settings) == [] and await store.get_test(pool, test_id) is None

    # A path outside the folder of trials is never followed.
    await store.add_type_test(pool, test_id=str(uuid.uuid4()), name="x", definition={}, path=str(outside), username="k")
    await pool.execute("UPDATE config_tests SET created_at = now() - interval '8 days'")
    assert (await retention.run(pool, settings)).trial_photos == 0 and outside.exists()
