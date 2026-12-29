import re
import uuid
from datetime import datetime, timedelta, timezone

from app.adapters.db import audit
from app.config import ROOT

from .test_admin import admin, login  # noqa: F401
from .test_review import PW

URL = "/v1/admin/audit"


async def ids(client, **params):
    r = await client.get(URL, params=params)
    assert r.status_code == 200, r.text
    return [e["id"] for e in r.json()["items"]]


async def test_filters_and_paging(admin, pool):
    page = str(uuid.uuid4())
    await audit.record(pool, "rina", "view", page)
    await audit.record(pool, "rina", "approve", page, {"changed": ["header_context.tanggal"]})
    await audit.record(pool, "worker", "clock_synced")
    entries = (await admin.get(URL)).json()["items"]
    assert [(e["actor"], e["action"]) for e in entries] == [
        ("worker", "clock_synced"), ("rina", "approve"), ("rina", "view"), ("kepala", "login")]
    assert entries[1]["page_id"] == page and entries[1]["detail"] == {"changed": ["header_context.tanggal"]}
    clock, approve, view, signin = [e["id"] for e in entries]
    assert await ids(admin, actor="rina") == [approve, view]
    assert await ids(admin, action="login") == [signin]
    assert await ids(admin, page_id=page, action="view") == [view]
    assert await ids(admin, limit=2) == [clock, approve]
    assert await ids(admin, limit=2, offset=2) == [view, signin]
    assert (await admin.get(URL, params={"actor": "rina", "limit": 1})).json()["total"] == 2
    soon = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    assert await ids(admin, since=soon) == [] and len(await ids(admin, until=soon)) == 4
    assert (await admin.get(URL, params={"action": "hapus"})).status_code == 422
    assert (await admin.get(f"{URL}/actors")).json() == ["kepala", "rina", "worker"]


async def test_name_typed_at_a_failed_login_is_shown_only_for_accounts(admin):
    for name in ("kepala", "kata-sandi-saya"):
        assert (await admin.post("/v1/review/login", json={"username": name, "password": PW + "x"})).status_code == 401
    r = await admin.get(URL, params={"action": "login_failed"})
    assert [e["actor"] for e in r.json()["items"]] == [None, "kepala"]
    assert "kata-sandi-saya" not in r.text + (await admin.get(f"{URL}/actors")).text


async def test_verify_reports_the_first_broken_entry(admin, pool):
    await audit.record(pool, "rina", "view", detail={"n": 1})
    await audit.record(pool, "rina", "view", detail={"n": 2})
    assert (await admin.get(f"{URL}/verify")).json() == {"ok": True, "broken_id": None, "checked": 3}
    broken = (await ids(admin))[1]
    await pool.execute("ALTER TABLE audit_log DISABLE TRIGGER audit_log_append_only")
    await pool.execute("UPDATE audit_log SET actor = 'lain' WHERE id = $1", broken)
    r = (await admin.get(f"{URL}/verify")).json()
    assert (r["ok"], r["broken_id"]) == (False, broken)


def test_every_action_is_known():
    """Listed for the filter, documented, and named in the dashboard."""
    source = "".join(p.read_text() for p in (ROOT / "app").rglob("*.py"))
    recorded = set(re.findall(r'audit\.record\([^"\n]*(?:"cli", |"worker", )?"(\w+)"(?=[,)])', source)) - {"cli", "worker"}
    assert recorded and recorded <= set(audit.ACTIONS)
    doc = (ROOT / "docs/database.md").read_text().split("Tindakan: ")[1].split("\n")[0]
    assert re.findall(r"`(\w+)`", doc) == list(audit.ACTIONS)
    text = (ROOT / "web/dashboard/src/lib/text.ts").read_text().split("ACTIONS: ")[1].split("};")[0]
    assert set(re.findall(r"^\t(\w+):", text, re.M)) == set(audit.ACTIONS)
