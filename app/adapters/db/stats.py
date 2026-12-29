"""Counts behind the dashboard cards. `profiles` None means every project."""

from datetime import datetime

from .pages import sample_sql

MINE = "($1::text[] IS NULL OR p.profile = ANY($1))"


async def read_per_day(pool, profiles: list[str] | None, days: list[datetime]) -> list[tuple[int, str, int]]:
    """(index in `days`, gate, pages) of pages read since days[0]. `days` holds the start of each day."""
    rows = await pool.fetch(
        f"""SELECT width_bucket(p.finished_at, $2::timestamptz[]) - 1 AS day, p.gate, count(*) AS n FROM pages p
            WHERE {MINE} AND p.finished_at >= $3 AND p.result IS NOT NULL GROUP BY 1, 2""", profiles, days, days[0])
    return [(r["day"], r["gate"], r["n"]) for r in rows]


async def read_between(pool, profiles: list[str] | None, since: datetime, until: datetime) -> int:
    return await pool.fetchval(
        f"""SELECT count(*) FROM pages p
            WHERE {MINE} AND p.finished_at >= $2 AND p.finished_at < $3 AND p.result IS NOT NULL""",
        profiles, since, until)


async def steps(pool, profiles: list[str] | None, since: datetime, below: int) -> dict[str, int]:
    """Where the pages received since then are now. Each page is in exactly one step."""
    rows = await pool.fetch(
        f"""SELECT CASE WHEN p.review_status IS NOT NULL THEN p.review_status       -- approved, rephoto
                        WHEN p.status IN ('queued', 'processing') THEN 'reading'
                        WHEN p.result IS NULL THEN 'unread'                         -- failed or out of time
                        WHEN p.gate IN ('red', 'yellow') THEN p.gate
                        WHEN {sample_sql("p", "$3")} THEN 'sample'
                        ELSE 'accepted' END AS step, count(*) AS n
            FROM pages p WHERE {MINE} AND p.created_at >= $2 GROUP BY 1""", profiles, since, below)
    return {r["step"]: r["n"] for r in rows}


async def approved(pool, profiles: list[str] | None, since: datetime) -> list:
    """What the model read and what the reviewer approved."""
    return await pool.fetch(
        f"""SELECT jsonb_build_object('header_context', p.result->'header_context',
                                      'extracted_records', p.result->'extracted_records') AS read, p.reviewed
            FROM pages p WHERE {MINE} AND p.review_status = 'approved' AND p.reviewed_at >= $2
                           AND p.result IS NOT NULL""", profiles, since)


async def ocr_confidence(pool, profiles: list[str] | None, since: datetime) -> dict:
    return dict(await pool.fetchrow(
        f"""SELECT avg(p.ocr_confidence) AS mean, count(*) AS pages,
                   count(*) FILTER (WHERE (p.result->'quality'->>'ocr_doubts')::int > 0) AS doubtful
            FROM pages p WHERE {MINE} AND p.finished_at >= $2 AND p.ocr_confidence IS NOT NULL""", profiles, since))


async def stage_seconds(pool, profiles: list[str] | None, since: datetime) -> dict[str, float]:
    """Average seconds per step that went well. 'waiting' is from upload to the first reading."""
    rows = await pool.fetch(
        """SELECT CASE e.stage WHEN 'started' THEN 'waiting' ELSE e.stage END AS stage,
                  avg(CASE e.stage WHEN 'started' THEN extract(epoch FROM e.at - p.created_at)::float8
                                   ELSE e.duration_s END) AS seconds
           FROM page_events e JOIN pages p USING (page_id)
           WHERE ($1::text[] IS NULL OR p.profile = ANY($1)) AND e.at >= $2 AND e.level = 'info'
             AND (e.stage IN ('ocr', 'map', 'read', 'compare', 'validate', 'locate') OR (e.stage = 'started' AND e.attempt = 1))
           GROUP BY 1""", profiles, since)
    return {r["stage"]: r["seconds"] for r in rows if r["seconds"] is not None}
