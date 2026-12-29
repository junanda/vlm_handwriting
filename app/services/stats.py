"""The figures on the dashboard cards, for today and the six days before it (web/dashboard/DESIGN.md)."""

import asyncio
from datetime import datetime, time, timedelta

from ..adapters.db import stats
from ..config import Settings
from ..domain.accuracy import compare
from ..domain.sampling import sample_below
from . import model_config

DAYS = 7
GATES = ("green", "yellow", "red")
STAGES = ("waiting", "ocr", "map", "read", "compare", "validate", "locate")


def day_starts(now: datetime) -> list[datetime]:
    """Midnight of each day in the server's time zone, oldest first."""
    today = now.astimezone().date()
    return [datetime.combine(today - timedelta(days=d), time.min).astimezone() for d in reversed(range(DAYS))]


async def summary(pool, s: Settings, profiles: list[str] | None) -> dict:
    now = datetime.now().astimezone()
    days, week = day_starts(now), timedelta(days=DAYS)
    since = days[0]

    by_day = [dict.fromkeys(GATES, 0) for _ in days]
    for day, gate, n in await stats.read_per_day(pool, profiles, days):
        by_day[day][gate] = n
    gates = {g: sum(d[g] for d in by_day) for g in GATES}

    pairs = await stats.approved(pool, profiles, since)
    scores = await asyncio.to_thread(lambda: [compare(r["read"], r["reviewed"]) for r in pairs])

    at = dict.fromkeys(("reading", "red", "yellow", "sample", "unread", "rephoto", "approved", "accepted"), 0)
    at |= await stats.steps(pool, profiles, since, sample_below(s.review_sample_pct))
    review = at["red"] + at["yellow"] + at["sample"]

    ocr = await stats.ocr_confidence(pool, profiles, since)
    seconds = await stats.stage_seconds(pool, profiles, since)
    return {
        "days": DAYS,
        "since": since.isoformat(timespec="seconds"),
        "processed": {
            "total": sum(gates.values()),
            # The same stretch one week earlier: up to this hour, so an unfinished day is not compared to a full one.
            "previous": await stats.read_between(pool, profiles, since - week, now - week),
            "gates": gates,
            "by_day": [{"date": d.date().isoformat()} | counts for d, counts in zip(days, by_day)],
        },
        "accuracy": {"pages": len(scores), "correct": sum(c for c, _ in scores), "fields": sum(f for _, f in scores)},
        "ocr_confidence": {"mean": None if ocr["mean"] is None else round(ocr["mean"], 4), "pages": ocr["pages"],
                           "doubtful_pages": ocr["doubtful"],
                           "limit": (await model_config.effective(pool, s)).settings.ocr_word_conf},
        "workflow": {"received": sum(at.values()), "done": at["approved"] + at["accepted"],
                     "running": at["reading"] + review, "stuck": at["unread"] + at["rephoto"]},
        "pipeline": {"reading": at["reading"], "review": review, "approved": at["approved"], "accepted": at["accepted"]},
        "exceptions": {"doubtful": at["yellow"], "broken_rules": at["red"], "unread": at["unread"],
                       "rephoto": at["rephoto"]},
        "stages": [{"stage": name, "seconds": round(seconds[name], 3)} for name in STAGES if name in seconds],
    }
