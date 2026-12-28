import dataclasses
import json
import os
import shutil
import time
from datetime import datetime, timedelta, timezone

import pytest

from app.adapters.db import audit, pages, users
from app.config import ROOT
from app.services import retention

from .test_review import PW, done_page, sampled, uuid_where


@pytest.fixture
def s(settings):
    return dataclasses.replace(settings, photo_retention_days=30)


async def age(pool, pid, days, review_status=None):
    when = datetime.now(timezone.utc) - timedelta(days=days)
    await pool.execute(
        """UPDATE pages SET finished_at = $2,
                  review_status = COALESCE($3, review_status),
                  reviewed_at = CASE WHEN $3::text IS NULL THEN reviewed_at ELSE $2 END
           WHERE page_id = $1""", pid, when, review_status)


def photo(s, pid):
    return s.upload_dir / f"{pid}.jpg"


async def test_only_pages_that_no_longer_need_the_photo(pool, s):
    approved_old = await done_page(pool, s, "yellow")
    await age(pool, approved_old, 31, "approved")
    rephoto_old = await done_page(pool, s, "red")
    await age(pool, rephoto_old, 31, "rephoto")
    approved_new = await done_page(pool, s, "yellow")
    await age(pool, approved_new, 5, "approved")
    green_old = await done_page(pool, s, "green", page_id=uuid_where(lambda u: not sampled(u)), reasons=[])
    await age(pool, green_old, 31)
    sample_old = await done_page(pool, s, "green", page_id=uuid_where(sampled), reasons=[])
    await age(pool, sample_old, 90)
    waiting = [await done_page(pool, s, g) for g in ("yellow", "red")]
    waiting.append(await done_page(pool, s, "red", status="failed"))
    for pid in waiting:
        await age(pool, pid, 90)

    rep = await retention.run(pool, s)
    assert rep.deleted == 3 and rep.refused == 0
    for pid in (approved_old, rephoto_old, green_old):
        assert not photo(s, pid).exists()
        assert (await pages.get_page(pool, pid))["photo_deleted_at"] is not None
    for pid in (approved_new, sample_old, *waiting):
        assert photo(s, pid).exists()
        assert (await pages.get_page(pool, pid))["photo_deleted_at"] is None

    entries = await pool.fetch("SELECT actor, page_id, detail FROM audit_log WHERE action = 'photo_delete'")
    reasons = {str(e["page_id"]): e["detail"]["reason"] for e in entries}
    assert reasons == {approved_old: "review:approved", rephoto_old: "review:rephoto", green_old: "green_auto"}
    assert all(e["actor"] == "retention" and len(e["detail"]["sha256"]) for e in entries)
    assert (await audit.verify(pool))[0]

    # Nothing left to do on the next run.
    assert (await retention.run(pool, s)).deleted == 0


async def test_dry_run_deletes_nothing(pool, s):
    pid = await done_page(pool, s)
    await age(pool, pid, 40, "approved")
    rep = await retention.run(pool, s, dry_run=True)
    assert rep.deleted == 1 and photo(s, pid).exists()
    assert (await pages.get_page(pool, pid))["photo_deleted_at"] is None
    assert await pool.fetchval("SELECT count(*) FROM audit_log") == 0


async def test_off_keeps_everything(pool, s):
    pid = await done_page(pool, s)
    await age(pool, pid, 400, "approved")
    assert (await retention.run(pool, dataclasses.replace(s, photo_retention_days=None))).deleted == 0


async def test_profile_override(pool, s, tmp_path):
    schemas = tmp_path / "schemas"
    shutil.copytree(ROOT / "schemas", schemas)
    for name, days in (("catatan_kesehatan", 7), ("logbook_operasional", None)):
        f = schemas / f"{name}.json"
        prof = json.loads(f.read_text())
        prof["photo_retention_days"] = days
        f.write_text(json.dumps(prof))
    s2 = dataclasses.replace(s, schemas_dir=schemas)

    health = await done_page(pool, s2, "yellow", profile="catatan_kesehatan")
    await age(pool, health, 8, "approved")
    logbook = await done_page(pool, s2, "yellow")
    await age(pool, logbook, 400, "approved")
    notes = await done_page(pool, s2, "yellow", profile="notulensi_rapat")
    await age(pool, notes, 8, "approved")

    await retention.run(pool, s2)
    assert not photo(s2, health).exists()      # 7 days for health records
    assert photo(s2, logbook).exists()         # null: keep
    assert photo(s2, notes).exists()           # default 30 days


async def test_file_outside_upload_dir_is_refused(pool, s, tmp_path):
    outside = tmp_path / "elsewhere.jpg"
    outside.write_bytes(b"x")
    pid = await done_page(pool, s)
    await pool.execute("UPDATE pages SET path = $2 WHERE page_id = $1", pid, str(outside))
    await age(pool, pid, 40, "approved")
    rep = await retention.run(pool, s)
    assert rep.refused == 1 and outside.exists()
    assert (await pages.get_page(pool, pid))["photo_deleted_at"] is None


async def test_missing_file_is_recorded_once(pool, s):
    pid = await done_page(pool, s)
    await age(pool, pid, 40, "approved")
    photo(s, pid).unlink()
    rep = await retention.run(pool, s)
    assert rep.already_gone == 1 and rep.deleted == 0
    assert (await pages.get_page(pool, pid))["photo_deleted_at"] is not None
    assert (await retention.run(pool, s)).already_gone == 0


async def test_old_temp_files_are_cleaned(pool, s):
    s.upload_dir.mkdir(parents=True, exist_ok=True)
    old, new = s.upload_dir / ".tmp-old", s.upload_dir / ".tmp-new"
    for f in (old, new):
        f.write_bytes(b"x")
    past = time.time() - 2 * 86400
    os.utime(old, (past, past))
    assert (await retention.run(pool, s)).tmp_removed == 1
    assert not old.exists() and new.exists()


async def test_review_ui_says_the_photo_was_deleted(client, pool, s):
    await users.add_user(pool, "rina", PW, "reviewer", ["logbook_operasional"])
    await client.post("/v1/review/login", json={"username": "rina", "password": PW})
    pid = await done_page(pool, s)
    await age(pool, pid, 40, "approved")
    await retention.run(pool, s)
    assert (await client.get(f"/v1/review/pages/{pid}/image")).status_code == 410
    assert (await client.get(f"/v1/review/pages/{pid}")).json()["page"]["photo_deleted_at"]


def test_profile_value_is_checked():
    from app.adapters.schema_registry import SchemaProfileError, _check_profile
    prof = json.loads((ROOT / "schemas/logbook_operasional.json").read_text())
    _check_profile("ok", prof | {"photo_retention_days": None})
    _check_profile("ok", prof | {"photo_retention_days": 14})
    for bad in (-1, "30", True):
        with pytest.raises(SchemaProfileError):
            _check_profile("x", prof | {"photo_retention_days": bad})
