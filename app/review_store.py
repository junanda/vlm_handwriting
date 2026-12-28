"""Review queries on PostgreSQL: the queue, the login lockout count and saving a decision."""

from datetime import timedelta

from . import audit


def sample_sql(alias: str = "p", param: str = "$2") -> str:
    """Green pages picked for the spot check: stable per page, about REVIEW_SAMPLE_PCT of them."""
    return f"get_byte(decode(md5({alias}.page_id::text), 'hex'), 0) < {param}"


def sample_below(pct: float) -> int:
    return round(pct * 256 / 100)


async def login_failures(pool, username: str, window: timedelta) -> int:
    return await pool.fetchval(
        "SELECT count(*) FROM audit_log WHERE actor = $1 AND action = 'login_failed' AND at > now() - $2::interval",
        username, window)


async def queue(pool, *, profiles: list[str] | None, below: int, reviewed: bool, gate: str | None,
                limit: int, offset: int) -> tuple[list, dict]:
    """Rows of one queue page, and how many pages per gate still wait. profiles=None means every project."""
    needs = f"(p.status = 'failed' OR p.gate IN ('yellow', 'red') OR (p.gate = 'green' AND {sample_sql()}))"
    base = f"""FROM pages p WHERE p.status IN ('done', 'failed')
               AND ($1::text[] IS NULL OR p.profile = ANY($1)) AND {needs}"""
    if reviewed:
        where, order = "p.review_status IS NOT NULL", "p.reviewed_at DESC"
    else:
        where, order = "p.review_status IS NULL", "(p.priority = 'high') DESC, p.created_at"
    rows = await pool.fetch(
        f"""SELECT p.page_id, p.profile, p.priority, p.status, p.gate, p.review_status, p.reviewed_by,
                   p.reviewed_at, p.created_at, p.finished_at, jsonb_array_length(p.review_reasons) AS n_issues
            {base} AND {where} AND ($3::text IS NULL OR p.gate = $3)
            ORDER BY {order} LIMIT $4 OFFSET $5""",
        profiles, below, gate, limit, offset)
    counts = await pool.fetchrow(
        f"""SELECT count(*) FILTER (WHERE p.gate = 'red') AS red,
                   count(*) FILTER (WHERE p.gate = 'yellow') AS yellow,
                   count(*) FILTER (WHERE p.gate = 'green') AS green
            {base} AND p.review_status IS NULL""", profiles, below)
    return rows, dict(counts)


async def save_decision(pool, page_id, *, version: int, status: str, reviewed: dict | None, note: str | None,
                        username: str, action: str, detail: dict) -> int | None:
    """Save the decision and its audit entry in one transaction. None when `version` is no longer current."""
    async with pool.acquire() as conn, conn.transaction():
        done = await conn.fetchval(
            """UPDATE pages SET review_status = $2, reviewed = $3, review_note = $4, reviewed_by = $5,
                      reviewed_at = now(), review_version = review_version + 1
               WHERE page_id = $1 AND review_version = $6 RETURNING review_version""",
            page_id, status, reviewed, note, username, version)
        if done is not None:
            await audit.record(conn, username, action, page_id, detail)
        return done
