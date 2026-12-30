"""Hash-chained audit log (brief §3 and C.2-R11): who viewed or changed which page, and when.

Each row stores sha256(previous hash + its own fields). Editing or deleting a row in the database
breaks the chain from that row on, and verify() reports where. The table trigger blocks UPDATE and
DELETE as well. Values a reviewer typed are not logged, only which fields changed. An entry whose time is earlier
than the previous one carries a clock_warning, so a clock that was set back is visible in the log.
"""

import hashlib
import json
from datetime import datetime, timezone

GENESIS = "0" * 64
LOCK_KEY = 4712
BACKWARDS_TOLERANCE_S = 1.0
ACTIONS = ("login", "login_failed", "logout", "view", "upload", "approve", "rephoto", "photo_delete", "requeue", "export",
           "config_change", "config_test", "document_type_save", "document_type_archive", "document_type_reviewers",
           "document_type_test",
           "user_add", "user_passwd", "user_disable",
           "clock_synced", "clock_unsynced", "clock_unknown")


def _digest(prev_hash: str, at: datetime, actor: str, action: str, page_id, detail: dict) -> str:
    body = json.dumps([prev_hash, at.isoformat(), actor, action, str(page_id) if page_id else None, detail],
                      sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(body.encode()).hexdigest()


async def record(conn, actor: str, action: str, page_id=None, detail: dict | None = None) -> None:
    """Append one entry. conn may be a pool or a connection inside the caller's transaction."""
    detail = detail or {}
    if hasattr(conn, "acquire"):
        async with conn.acquire() as c, c.transaction():
            return await _append(c, actor, action, page_id, detail)
    async with conn.transaction():
        await _append(conn, actor, action, page_id, detail)


async def _append(conn, actor, action, page_id, detail) -> None:
    await conn.execute("SELECT pg_advisory_xact_lock($1)", LOCK_KEY)
    last = await conn.fetchrow("SELECT hash, at FROM audit_log ORDER BY id DESC LIMIT 1")
    prev = last["hash"] if last else GENESIS
    at = datetime.now(timezone.utc)
    if last and (back := (last["at"] - at).total_seconds()) > BACKWARDS_TOLERANCE_S:
        # The clock was set back (wrong time after a power cut, then corrected). Kept in the hashed row.
        detail = detail | {"clock_warning": f"jam server {back:.0f} detik lebih awal dari entri sebelumnya"}
    await conn.execute(
        """INSERT INTO audit_log (at, actor, action, page_id, detail, prev_hash, hash)
           VALUES ($1, $2, $3, $4, $5, $6, $7)""",
        at, actor, action, page_id, detail, prev, _digest(prev, at, actor, action, page_id, detail))


async def verify(pool) -> tuple[bool, int | None, int]:
    """Returns (ok, id of the first broken row, rows checked)."""
    prev, n = GENESIS, 0
    async with pool.acquire() as conn, conn.transaction():
        async for r in conn.cursor("SELECT * FROM audit_log ORDER BY id"):
            n += 1
            if r["prev_hash"] != prev or r["hash"] != _digest(prev, r["at"], r["actor"], r["action"],
                                                               r["page_id"], r["detail"]):
                return False, r["id"], n
            prev = r["hash"]
    return True, None, n


async def search(pool, *, actor: str | None = None, action: str | None = None, page_id=None,
                 since: datetime | None = None, until: datetime | None = None, limit: int = 15,
                 offset: int = 0) -> tuple[list[dict], int]:
    """Newest first, and how many match in total. The name typed at a failed login is only shown when it is an
    account: people type their password in that field by mistake."""
    where = """($1::text IS NULL OR a.actor = $1) AND ($2::text IS NULL OR a.action = $2)
               AND ($3::uuid IS NULL OR a.page_id = $3)
               AND ($4::timestamptz IS NULL OR a.at >= $4) AND ($5::timestamptz IS NULL OR a.at < $5)"""
    args = (actor, action, page_id, since, until)
    rows = await pool.fetch(
        f"""SELECT a.id, a.at, a.action, a.page_id, a.detail,
                   CASE WHEN a.action <> 'login_failed' OR u.username IS NOT NULL THEN a.actor END AS actor
            FROM audit_log a LEFT JOIN users u ON u.username = a.actor
            WHERE {where} ORDER BY a.id DESC LIMIT $6 OFFSET $7""", *args, limit, offset)
    total = await pool.fetchval(f"SELECT count(*) FROM audit_log a WHERE {where}", *args)
    return [{"id": r["id"], "at": r["at"].isoformat(timespec="seconds"), "actor": r["actor"], "action": r["action"],
             "page_id": str(r["page_id"]) if r["page_id"] else None, "detail": r["detail"]} for r in rows], total


async def actors(pool) -> list[str]:
    """Everyone in the log: people and the system's own programs. Not the names typed at failed logins."""
    return [r["actor"] for r in await pool.fetch(
        "SELECT DISTINCT actor FROM audit_log WHERE action <> 'login_failed' ORDER BY actor")]


async def for_page(pool, page_id: str) -> list[dict]:
    rows = await pool.fetch("SELECT id, at, actor, action, detail FROM audit_log WHERE page_id = $1 ORDER BY id",
                            page_id)
    return [{"id": r["id"], "at": r["at"].isoformat(timespec="seconds"), "actor": r["actor"],
             "action": r["action"], "detail": r["detail"]} for r in rows]
