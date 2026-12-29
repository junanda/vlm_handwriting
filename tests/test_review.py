import hashlib
import uuid

import asyncpg
import pytest

from app.adapters.db import audit, pages, users

from .conftest import add_page, jpeg_bytes

PW = "kata-sandi-panjang"

LOGBOOK = {
    "document_type": "logbook_harian_teknisi",
    "page_number_detected": 3,
    "header_context": {"tanggal": "2026-12-20", "lokasi_atau_unit": "Gardu 4", "petugas_piket": "Budi"},
    "extracted_records": [
        {"jam": "08:00", "aktivitas_atau_temuan": "Cek panel", "status": "Normal", "tindak_lanjut": None,
         "paraf": True, "field_flags": ["jam"]},
        {"jam": "09:3?", "aktivitas_atau_temuan": "Ganti sekring", "status": "Selesai", "tindak_lanjut": None,
         "paraf": True, "field_flags": []},
    ],
}


def sampled(page_id: str, threshold: int = 13) -> bool:
    return hashlib.md5(page_id.encode()).digest()[0] < threshold


def uuid_where(pred) -> str:
    while True:
        u = str(uuid.uuid4())
        if pred(u):
            return u


async def done_page(pool, settings, gate="yellow", profile="logbook_operasional", page_id=None, reasons=None,
                    status="done", data=LOGBOOK):
    path = settings.upload_dir / f"{page_id or uuid.uuid4()}.jpg"
    pid = await add_page(pool, page_id=page_id, profile=profile, path=str(path))
    path = settings.upload_dir / f"{pid}.jpg"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(jpeg_bytes())
    await pool.execute("UPDATE pages SET path = $2 WHERE page_id = $1", pid, str(path))
    reasons = reasons if reasons is not None else ["extracted_records[0].jam: ditandai model sebagai ragu",
                                                   "extracted_records[1].jam: karakter tidak terbaca: '09:3?'"]
    result = {"model": "m", "document_metadata": {"review_gate": gate, "review_reasons": reasons,
                                                   "document_type": data["document_type"],
                                                   "page_number_detected": data["page_number_detected"]},
              "header_context": data["header_context"], "extracted_records": data["extracted_records"],
              "quality": {"latency_s": 2.0}}
    await pages.finish(pool, pid, status=status, gate=gate, review_reasons=reasons, latency_s=2.0,
                       result=None if status == "failed" else result, error="model mati" if status == "failed" else None)
    return pid


@pytest.fixture
async def reviewer(client, pool):
    await users.add_user(pool, "rina", PW, "reviewer", ["logbook_operasional"])
    r = await client.post("/v1/review/login", json={"username": "rina", "password": PW})
    assert r.status_code == 200
    return client


def corrected(**changes):
    data = {k: (v.copy() if isinstance(v, dict) else v) for k, v in LOGBOOK.items()}
    data["extracted_records"] = [dict(r) for r in LOGBOOK["extracted_records"]]
    data["extracted_records"][1]["jam"] = "09:30"
    for k, v in changes.items():
        data[k] = v
    return data


async def test_login_sets_strict_httponly_cookie_and_logs(client, pool):
    await users.add_user(pool, "rina", PW)
    r = await client.post("/v1/review/login", json={"username": "rina", "password": PW})
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    assert (await client.get("/v1/review/me")).json()["username"] == "rina"
    token = client.cookies["ocr_review"]
    assert await pool.fetchval("SELECT count(*) FROM sessions WHERE token_hash = $1", token) == 0  # only the hash
    await client.post("/v1/review/logout")
    assert (await client.get("/v1/review/me")).status_code == 401
    actions = [r["action"] for r in await pool.fetch("SELECT action FROM audit_log ORDER BY id")]
    assert actions == ["login", "logout"]


async def test_wrong_password_and_lockout(client, pool):
    await users.add_user(pool, "rina", PW)
    for _ in range(5):
        assert (await client.post("/v1/review/login", json={"username": "rina", "password": "salah"})).status_code == 401
    assert (await client.post("/v1/review/login", json={"username": "rina", "password": PW})).status_code == 429
    assert (await client.post("/v1/review/login", json={"username": "tidak-ada", "password": "x"})).status_code == 401


async def test_review_api_needs_login(client, pool, settings):
    pid = await done_page(pool, settings)
    assert (await client.get("/v1/review/pages")).status_code == 401
    assert (await client.get(f"/v1/review/pages/{pid}")).status_code == 401
    assert (await client.get(f"/v1/review/pages/{pid}/image")).status_code == 401


async def test_queue_holds_yellow_red_failed_and_a_green_sample(reviewer, pool, settings):
    yellow = await done_page(pool, settings, "yellow")
    red = await done_page(pool, settings, "red")
    failed = await done_page(pool, settings, "red", status="failed")
    green_in = await done_page(pool, settings, "green", page_id=uuid_where(sampled), reasons=[])
    green_out = await done_page(pool, settings, "green", page_id=uuid_where(lambda u: not sampled(u)), reasons=[])
    other_project = await done_page(pool, settings, "red", profile="catatan_kesehatan")
    await add_page(pool)  # still queued

    body = (await reviewer.get("/v1/review/pages")).json()
    ids = {i["page_id"] for i in body["items"]}
    assert ids == {yellow, red, failed, green_in}
    assert green_out not in ids and other_project not in ids
    assert body["todo"] == {"red": 2, "yellow": 1, "green": 1}
    reds = (await reviewer.get("/v1/review/pages?gate=red")).json()["items"]
    assert {i["page_id"] for i in reds} == {red, failed}
    assert (await reviewer.get(f"/v1/review/pages/{other_project}")).status_code == 404


async def test_page_detail_is_logged_and_has_issues(reviewer, pool, settings):
    pid = await done_page(pool, settings)
    d = (await reviewer.get(f"/v1/review/pages/{pid}")).json()
    assert d["model"]["data"]["extracted_records"][1]["jam"] == "09:3?"
    assert {"path": "extracted_records[0].jam", "message": "ditandai model sebagai ragu"} in d["issues"]
    assert d["page"]["version"] == 0 and d["reviewed"] is None
    assert "extracted_records" in d["profile"]["output_schema"]["properties"]
    img = await reviewer.get(f"/v1/review/pages/{pid}/image")
    assert img.status_code == 200 and img.content[:2] == b"\xff\xd8"
    assert await pool.fetchval("SELECT count(*) FROM audit_log WHERE action = 'view' AND page_id = $1", pid) == 1


async def test_boxes_can_be_fetched_later_without_a_second_view(reviewer, pool, settings):
    pid = await done_page(pool, settings)
    assert (await reviewer.get(f"/v1/review/pages/{pid}")).json()["locations"] is None
    assert (await reviewer.get(f"/v1/review/pages/{pid}/locations")).json() is None
    found = {"model": "m", "asked": 1, "boxes": {"extracted_records[0].jam": [0.1, 0.2, 0.3, 0.4]}}
    await pages.set_locations(pool, pid, found)
    assert (await reviewer.get(f"/v1/review/pages/{pid}/locations")).json() == found
    assert await pool.fetchval("SELECT count(*) FROM audit_log WHERE action = 'view' AND page_id = $1", pid) == 1
    other = await done_page(pool, settings, profile="catatan_kesehatan")
    assert (await reviewer.get(f"/v1/review/pages/{other}/locations")).status_code == 404


async def test_failed_page_starts_with_empty_form(reviewer, pool, settings):
    pid = await done_page(pool, settings, "red", status="failed", reasons=[])
    d = (await reviewer.get(f"/v1/review/pages/{pid}")).json()
    assert d["model"]["data"]["extracted_records"] == []
    assert d["model"]["data"]["header_context"] == {"tanggal": None, "lokasi_atau_unit": None, "petugas_piket": None}
    assert d["issues"] == [{"path": "(proses)", "message": "model mati"}]


async def test_check_reports_remaining_issues(reviewer, pool, settings):
    pid = await done_page(pool, settings)
    r = await reviewer.post(f"/v1/review/pages/{pid}/check", json={"data": LOGBOOK})
    assert [i["path"] for i in r.json()["issues"]] == ["extracted_records[1].jam"]
    r = await reviewer.post(f"/v1/review/pages/{pid}/check", json={"data": corrected()})
    assert r.json()["issues"] == []


async def test_approve_keeps_model_output_and_logs_changed_fields_only(reviewer, client, pool, settings):
    pid = await done_page(pool, settings)
    r = await reviewer.post(f"/v1/review/pages/{pid}", json={"decision": "approve", "data": corrected(), "version": 0})
    assert r.status_code == 200 and r.json()["review_status"] == "approved" and r.json()["version"] == 1

    rec = await pages.get_page(pool, pid)
    assert rec["result"]["extracted_records"][1]["jam"] == "09:3?"
    assert rec["reviewed"]["extracted_records"][1]["jam"] == "09:30"
    assert rec["reviewed"]["extracted_records"][0]["field_flags"] == []
    assert rec["reviewed_by"] == "rina"

    entry = await pool.fetchrow("SELECT detail FROM audit_log WHERE action = 'approve'")
    assert entry["detail"]["changed"] == ["extracted_records[1].jam"]
    assert "09:30" not in str(entry["detail"])

    res = (await client.get(f"/v1/pages/{pid}/result")).json()
    assert res["human_review"]["data"]["extracted_records"][1]["jam"] == "09:30"
    assert res["extracted_records"][1]["jam"] == "09:3?"
    assert (await reviewer.get("/v1/review/pages")).json()["items"] == []
    done = (await reviewer.get("/v1/review/pages?queue=done")).json()["items"]
    assert [i["page_id"] for i in done] == [pid]


async def test_schema_error_is_refused_and_rule_issue_needs_confirmation(reviewer, pool, settings):
    pid = await done_page(pool, settings)
    bad = corrected(document_type="buku_lain")
    r = await reviewer.post(f"/v1/review/pages/{pid}", json={"decision": "approve", "data": bad, "version": 0})
    assert r.status_code == 422 and r.json()["detail"]["issues"][0]["kind"] == "schema"

    odd = corrected()
    odd["header_context"]["tanggal"] = "20 Des"
    r = await reviewer.post(f"/v1/review/pages/{pid}", json={"decision": "approve", "data": odd, "version": 0})
    assert r.status_code == 409 and r.json()["detail"]["issues"][0]["path"] == "header_context.tanggal"
    r = await reviewer.post(f"/v1/review/pages/{pid}",
                            json={"decision": "approve", "data": odd, "version": 0, "accept_issues": True})
    assert r.status_code == 200
    entry = await pool.fetchrow("SELECT detail FROM audit_log WHERE action = 'approve'")
    assert entry["detail"]["accepted_issues"] == ["header_context.tanggal"]


async def test_two_reviewers_on_one_page(reviewer, pool, settings):
    pid = await done_page(pool, settings)
    body = {"decision": "approve", "data": corrected(), "version": 0}
    assert (await reviewer.post(f"/v1/review/pages/{pid}", json=body)).status_code == 200
    r = await reviewer.post(f"/v1/review/pages/{pid}", json=body)
    assert r.status_code == 409 and r.json()["detail"]["version"] == 1
    assert (await reviewer.post(f"/v1/review/pages/{pid}", json=body | {"version": 1})).status_code == 200


async def test_rephoto_needs_a_note_and_reaches_the_phone(reviewer, client, pool, settings):
    pid = await done_page(pool, settings, "red")
    assert (await reviewer.post(f"/v1/review/pages/{pid}", json={"decision": "rephoto", "version": 0})).status_code == 422
    r = await reviewer.post(f"/v1/review/pages/{pid}",
                            json={"decision": "rephoto", "note": "Foto buram di bagian bawah", "version": 0})
    assert r.status_code == 200
    status = (await client.post("/v1/pages/status", json={"page_ids": [pid]})).json()[pid]
    assert status["review_status"] == "rephoto" and status["review_note"] == "Foto buram di bagian bawah"


async def test_posts_must_be_json(reviewer, pool, settings):
    pid = await done_page(pool, settings)
    r = await reviewer.post(f"/v1/review/pages/{pid}", data={"decision": "rephoto", "note": "x", "version": "0"})
    assert r.status_code == 415


async def test_missing_photo_is_410(reviewer, pool, settings):
    pid = await done_page(pool, settings)
    (settings.upload_dir / f"{pid}.jpg").unlink()
    assert (await reviewer.get(f"/v1/review/pages/{pid}/image")).status_code == 410


async def test_admin_sees_every_project(client, pool, settings):
    await users.add_user(pool, "admin1", PW, "admin")
    await client.post("/v1/review/login", json={"username": "admin1", "password": PW})
    pid = await done_page(pool, settings, "red", profile="catatan_kesehatan")
    assert [i["page_id"] for i in (await client.get("/v1/review/pages")).json()["items"]] == [pid]


async def test_audit_log_is_append_only_and_chained(pool):
    for i in range(3):
        await audit.record(pool, "rina", "view", str(uuid.uuid4()), {"n": i})
    assert await audit.verify(pool) == (True, None, 3)
    with pytest.raises(asyncpg.RaiseError):
        await pool.execute("UPDATE audit_log SET actor = 'lain' WHERE id = 2")
    with pytest.raises(asyncpg.RaiseError):
        await pool.execute("DELETE FROM audit_log WHERE id = 2")

    # Someone with owner rights switches the trigger off and edits a row: the chain shows it.
    await pool.execute("ALTER TABLE audit_log DISABLE TRIGGER audit_log_append_only")
    await pool.execute("UPDATE audit_log SET detail = '{\"n\": 9}' WHERE id = 2")
    ok, bad, _ = await audit.verify(pool)
    assert not ok and bad == 2


def test_password_hashing():
    h = users.hash_password(PW)
    assert h.startswith("scrypt$") and PW not in h
    assert users.check_password(PW, h) and not users.check_password("salah", h)
    assert not users.check_password(PW, "rusak")
