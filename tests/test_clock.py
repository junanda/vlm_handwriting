from datetime import datetime, timedelta

import pytest

from app.adapters import clock
from app.adapters.clock import ClockStatus, parse_chrony
from app.adapters.db import audit
from app.entrypoints import worker

NOW = 1_800_000_000.0


def chrony(stratum=3, ref_age=60.0, offset=0.0004, leap="Normal"):
    ref = NOW - ref_age if ref_age is not None else 0
    return f"C0A80001,ntp.example,{stratum},{ref},{offset},0.0,0.0,1.0,0.0,0.1,0.01,0.001,64.0,{leap}"


def test_chrony_synced():
    st = parse_chrony(chrony(), 1.0, now=NOW)
    assert st.synced and st.source == "chrony" and st.stratum == 3 and st.last_sync_age_s == 60


@pytest.mark.parametrize("line, why", [
    (chrony(leap="Not synchronised", stratum=0, ref_age=None), "belum pernah"),
    (chrony(ref_age=3 * 86400), "72 jam"),
    (chrony(offset=-4.2), "-4.20 detik"),
])
def test_chrony_not_trusted(line, why):
    st = parse_chrony(line, 1.0, now=NOW)
    assert st.synced is False and why in st.detail


def test_fallbacks():
    def only(cmd_out):
        return lambda cmd: cmd_out.get(cmd[0])
    assert clock.check(run=only({"timedatectl": "yes"})) == ClockStatus(True, "timesyncd", detail="tersinkron (timesyncd)")
    assert clock.check(run=only({"timedatectl": "no"})).synced is False
    assert clock.check(run=only({"chronyc": "rusak"})).synced is None
    assert clock.check(run=only({})).source == "none"


async def test_audit_flags_a_clock_set_back(pool, monkeypatch):
    real = datetime

    class Ahead(datetime):
        @classmethod
        def now(cls, tz=None):
            return real.now(tz) + timedelta(minutes=10)

    monkeypatch.setattr(audit, "datetime", Ahead)
    await audit.record(pool, "rina", "view")
    monkeypatch.setattr(audit, "datetime", real)
    await audit.record(pool, "rina", "view")
    await audit.record(pool, "rina", "view")
    rows = await pool.fetch("SELECT detail FROM audit_log ORDER BY id")
    assert "clock_warning" not in rows[0]["detail"]
    assert "lebih awal" in rows[1]["detail"]["clock_warning"]
    assert "clock_warning" not in rows[2]["detail"]  # flagged once, where the clock went back
    assert (await audit.verify(pool))[0]


async def test_worker_logs_clock_changes_only(pool, settings):
    w = worker.Worker(settings, pool)
    states = iter([ClockStatus(True, "chrony", detail="ok"), ClockStatus(True, "chrony", detail="ok"),
                   ClockStatus(False, "chrony", detail="tidak ada sumber"), ClockStatus(True, "chrony", detail="ok")])
    w.clock_check = lambda _max: next(states)
    for _ in range(4):
        await w.watch_clock()
    rows = await pool.fetch("SELECT actor, action, detail FROM audit_log ORDER BY id")
    assert [r["action"] for r in rows] == ["clock_synced", "clock_unsynced", "clock_synced"]
    assert rows[0]["detail"]["at_start"] is True and rows[1]["detail"]["at_start"] is False
    assert all(r["actor"] == "worker" for r in rows)


async def test_health_and_review_report_the_clock(client, pool, monkeypatch):
    from app.adapters.db import users
    monkeypatch.setattr(clock, "check", lambda _max: ClockStatus(False, "chrony", detail="selisih +5.00 detik"))
    h = (await client.get("/healthz")).json()
    assert h["ok"] and h["clock"]["synced"] is False
    await users.add_user(pool, "rina", "kata-sandi-panjang")
    await client.post("/v1/review/login", json={"username": "rina", "password": "kata-sandi-panjang"})
    assert (await client.get("/v1/review/me")).json()["clock"]["detail"] == "selisih +5.00 detik"
