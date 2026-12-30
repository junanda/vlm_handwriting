"""Versions of the model settings chosen in the dashboard (model_config) and trial readings (config_tests)."""

from datetime import timedelta

from . import audit

QUEUED, RUNNING, DONE, FAILED = "queued", "running", "done", "failed"
# A trial nobody picked up by then is no longer what the admin is looking at.
TEST_WAIT = timedelta(minutes=30)


async def latest(pool):
    return await pool.fetchrow("SELECT * FROM model_config ORDER BY version DESC LIMIT 1")


async def get(pool, version: int):
    return await pool.fetchrow("SELECT * FROM model_config WHERE version = $1", version)


async def history(pool, limit: int = 50) -> list:
    return await pool.fetch("SELECT * FROM model_config ORDER BY version DESC LIMIT $1", limit)


async def add(pool, *, base: int, settings: dict, changes: dict, username: str, restored_from: int | None) -> int | None:
    """Save the version after `base` with its audit entry. None when someone else saved one first."""
    async with pool.acquire() as conn, conn.transaction():
        version = await conn.fetchval(
            """INSERT INTO model_config (version, created_by, settings, changes, restored_from)
               SELECT $1 + 1, $2, $3, $4, $5 WHERE COALESCE((SELECT max(version) FROM model_config), 0) = $1
               ON CONFLICT DO NOTHING RETURNING version""", base, username, settings, changes, restored_from)
        if version is not None:
            await audit.record(conn, username, "config_change", detail={
                "version": version, "changes": changes, "restored_from": restored_from})
        return version


async def add_test(pool, *, page_id: str, settings: dict, username: str) -> str | None:
    """Queue a trial reading. None while another one is unfinished."""
    async with pool.acquire() as conn, conn.transaction():
        test_id = await conn.fetchval(
            """INSERT INTO config_tests (page_id, settings, created_by) VALUES ($1, $2, $3)
               ON CONFLICT DO NOTHING RETURNING test_id""", page_id, settings, username)
        if test_id is None:
            return None
        await audit.record(conn, username, "config_test", page_id, {"settings": settings})
        return str(test_id)


async def add_type_test(pool, *, test_id: str, name: str, definition: dict, path: str, username: str) -> bool:
    """Queue a trial of a document type on a photo of its own. False while another trial is unfinished."""
    async with pool.acquire() as conn, conn.transaction():
        added = await conn.fetchval(
            """INSERT INTO config_tests (test_id, settings, type_name, definition, path, created_by)
               VALUES ($1, '{}', $2, $3, $4, $5) ON CONFLICT DO NOTHING RETURNING test_id""",
            test_id, name, definition, path, username)
        if added:
            await audit.record(conn, username, "document_type_test", detail={"type": name})
        return bool(added)


async def get_test(pool, test_id):
    return await pool.fetchrow("SELECT * FROM config_tests WHERE test_id = $1", test_id)


async def test_waiting(pool) -> bool:
    return await pool.fetchval(
        "SELECT EXISTS (SELECT 1 FROM config_tests WHERE status = 'queued' AND created_at > now() - $1::interval)", TEST_WAIT)


async def claim_test(pool):
    return await pool.fetchrow(
        """UPDATE config_tests SET status = 'running', started_at = now()
           WHERE test_id = (SELECT test_id FROM config_tests
                            WHERE status = 'queued' AND created_at > now() - $1::interval
                            ORDER BY created_at LIMIT 1 FOR UPDATE SKIP LOCKED)
           RETURNING *""", TEST_WAIT)


async def finish_test(pool, test_id, *, result: dict | None = None, error: str | None = None) -> None:
    await pool.execute(
        """UPDATE config_tests SET status = $2, result = $3, error = $4, finished_at = now()
           WHERE test_id = $1 AND status = 'running'""", test_id, FAILED if error else DONE, result, error)


async def expire_tests(pool, running_s: float) -> None:
    """Close trials no worker took, and those whose worker died."""
    await pool.execute(
        """UPDATE config_tests SET status = 'failed', finished_at = now(),
                  error = CASE status WHEN 'queued' THEN 'tidak ada worker yang mengambil uji ini'
                                      ELSE 'worker berhenti sebelum uji selesai' END
           WHERE (status = 'queued' AND created_at <= now() - $1::interval)
              OR (status = 'running' AND started_at <= now() - $2::interval)""", TEST_WAIT, timedelta(seconds=running_s))


async def old_test_photos(pool, days: float) -> list[str]:
    rows = await pool.fetch("SELECT path FROM config_tests WHERE path IS NOT NULL AND created_at < now() - $1::interval",
                            timedelta(days=days))
    return [r["path"] for r in rows]


async def purge_tests(pool, days: float) -> int:
    done = await pool.execute("DELETE FROM config_tests WHERE created_at < now() - $1::interval", timedelta(days=days))
    return int(done.split()[-1])
