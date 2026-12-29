"""What the dashboard shows about the running system."""

import asyncio
from datetime import datetime

from ..adapters import broker, health
from ..adapters.db import events, pages, reviews
from ..adapters.db import model_config as config_store
from ..adapters.schema_registry import load_profiles
from ..config import Settings, model_settings, safe_url
from ..domain.jobs import in_window, next_window_start, parse_window
from ..domain.sampling import is_sampled, sample_below
from . import model_config

WORKER_ALIVE_S = 30
DISK_LOW_PCT = 10
STUCK_S = 15 * 60  # longer than the longest retry delay (RETRY_STEPS_S), during which waiting is normal


def steps_of(profile: dict, pipeline_mode: str) -> list[str]:
    """The stages (page_events) a page of this kind goes through while it is read."""
    steps = ["ocr", "map"] if (profile.get("pipeline") or pipeline_mode) == "pola2" else ["read"]
    return steps + (["compare"] if profile.get("self_consistency") else []) + ["validate"]


async def overview(pool, channel, s: Settings, profiles: list[str] | None) -> dict:
    """Counts and pages in progress for the given projects; None means all of them."""
    window, now = parse_window(s.schedule_window), datetime.now().astimezone()
    nxt = next_window_start(window, now)
    try:
        waiting = await asyncio.wait_for(broker.waiting(channel, s.queue_name), 3)
    except Exception:
        waiting = None  # RabbitMQ is down; the rest is still worth showing
    processing = await pages.in_progress(pool, profiles)
    if processing:
        mode, known = (await model_config.effective(pool, s)).settings.pipeline_mode, load_profiles(s.schemas_dir)
        for p in processing:
            p["steps"] = steps_of(known.get(p["profile"], {}), mode)
    return {
        "pages": await pages.count_by_status(pool, profiles),
        "gates": await pages.count_by_gate(pool, profiles),
        "todo": await reviews.todo_counts(pool, profiles, sample_below(s.review_sample_pct)),
        "processing": processing,  # with the steps of each page and the last one it finished
        "waiting": waiting,
        "schedule_window": s.schedule_window or None,
        "processing_now_allowed": in_window(window, now),
        "next_window_start": nxt.isoformat(timespec="minutes") if nxt else None,
    }


async def system_health(pool, channel, s: Settings) -> dict:
    async def ok(awaitable) -> bool:
        try:
            await asyncio.wait_for(awaitable, 3)
            return True
        except Exception:
            return False

    s = (await model_config.effective(pool, s)).settings
    urls = {"vlm": s.vlm_base_url}
    if s.pipeline_mode == "pola2" or any(p.get("pipeline") == "pola2" for p in load_profiles(s.schemas_dir).values()):
        urls["ocr"] = s.ocr_base_url
    reachable = await asyncio.gather(*(asyncio.to_thread(health.model_server, u, s.vlm_api_key) for u in urls.values()))
    workers = await events.workers(pool, WORKER_ALIVE_S)
    disk = await asyncio.to_thread(health.disk_free, s.upload_dir)
    queued, processing, idle_s = await pages.reading_activity(pool)
    stuck = (queued > 0 and processing == 0 and idle_s > max(STUCK_S, 1.5 * max(s.retry_steps_s))
             and in_window(parse_window(s.schedule_window), datetime.now().astimezone()))
    return {
        "queue": {"ok": not stuck, "queued": queued, "idle_s": None if idle_s is None else round(idle_s)},
        "postgres": {"ok": await ok(pool.fetchval("SELECT 1"))},
        "rabbitmq": {"ok": await ok(broker.waiting(channel, s.queue_name))},
        "model_servers": [{"name": n, "url": safe_url(u), "ok": up} for (n, u), up in zip(urls.items(), reachable)],
        "workers": {"ok": any(w["online"] for w in workers), "items": workers},
        "disk": disk | {"ok": disk["free_pct"] >= DISK_LOW_PCT},
    }


async def configuration(pool, s: Settings) -> dict:
    """Settings in effect here and in each worker: they differ when their environments do."""
    now, history = await model_config.effective(pool, s), await config_store.history(pool)
    s, chosen = now.settings, now.source == "dashboard"
    return {
        "version": now.version,
        "latest": history[0]["version"] if history else 0,  # differs when the newest version cannot be used
        "problem": now.problem,
        "settings": {k: v | ({"source": "dashboard"} if chosen and k in model_config.EDITABLE else {})
                     for k, v in model_settings(s).items()},
        "history": [{"version": r["version"], "at": r["created_at"].isoformat(timespec="seconds"), "by": r["created_by"],
                     "changes": r["changes"], "restored_from": r["restored_from"], "environment": not r["settings"]}
                    for r in history],
        "profiles": [{"name": n, "project_name": p["project_name"], "pipeline": p.get("pipeline") or s.pipeline_mode,
                      "pipeline_source": "profile" if p.get("pipeline") else "settings",
                      "self_consistency": bool(p.get("self_consistency"))}
                     for n, p in load_profiles(s.schemas_dir).items()],
        "workers": [{k: w[k] for k in ("worker_id", "online", "config")} for w in await events.workers(pool, WORKER_ALIVE_S)],
    }


def needs_review(change: dict, below: int) -> bool:
    """The same rule as the review queue, for one change from the feed."""
    if change["review_status"] or change["status"] not in (pages.DONE, pages.FAILED):
        return False
    return change["status"] == pages.FAILED or change["gate"] in ("yellow", "red") or is_sampled(change["page_id"], below)
