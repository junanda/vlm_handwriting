"""Model settings from the dashboard (docs/prd-dashboard.md, 5.7), laid over those from the environment.

A saved version holds every value in EDITABLE, or nothing to follow the environment. Workers look up the
newest version before each page. A photo is only ever sent to a server listed in the environment: that is
checked when a version is saved and again each time it is used.
"""

import asyncio
import logging
import uuid
from dataclasses import dataclass, replace

from ..adapters import health
from ..adapters.db import document_types, events, pages
from ..adapters.db import model_config as store
from ..config import Settings, safe_url
from . import review

log = logging.getLogger("ocr.config")
EDITABLE = ("pipeline_mode", "vlm_base_url", "vlm_model", "img_max_side", "ocr_base_url", "ocr_model", "ocr_max_side",
            "ocr_word_conf")
STAGES = (("vlm_base_url", "vlm_model"), ("ocr_base_url", "ocr_model"))
TEST_KEEP_DAYS = 7  # results of trials hold page content
BUSY = "uji lain masih berjalan; tunggu sampai selesai"


class ConfigError(Exception):
    """A refused change; str() is the message for the admin."""


class Invalid(ConfigError):
    pass


class Conflict(ConfigError):
    pass


@dataclass(frozen=True)
class Effective:
    settings: Settings
    version: int  # 0: no version saved, the environment applies
    source: str  # "dashboard" or "environment"
    problem: str | None = None


def allowed_servers(s: Settings) -> dict[str, str]:
    """Address as shown -> address to call, which may hold a password."""
    out: dict[str, str] = {}
    for url in (s.vlm_base_url, s.ocr_base_url, *s.model_servers):
        out.setdefault(safe_url(url), url)
    return out


def values_of(s: Settings) -> dict:
    return {k: safe_url(getattr(s, k)) if k.endswith("_url") else getattr(s, k) for k in EDITABLE}


def apply(s: Settings, values: dict) -> Settings:
    servers = allowed_servers(s)
    known = {k: v for k, v in values.items() if k in EDITABLE}
    for k, v in known.items():
        if k.endswith("_url"):
            if v not in servers:
                raise Invalid(f"server {v} tidak ada di daftar server model")
            known[k] = servers[v]
    return replace(s, **known)


async def effective(pool, s: Settings) -> Effective:
    row = await store.latest(pool)
    if row is None or not row["settings"]:
        return Effective(s, row["version"] if row else 0, "environment")
    try:
        return Effective(apply(s, row["settings"]), row["version"], "dashboard")
    except Invalid as e:
        # The server was taken off the list. Reading goes on with the environment's settings, never with that server.
        log.warning("model settings version %d not used: %s", row["version"], e)
        return Effective(s, 0, "environment", f"Versi {row['version']} tidak dipakai: {e}.")


async def servers(s: Settings) -> list[dict]:
    """The servers to choose from and the models each one offers; models is None when it does not answer."""
    allowed = allowed_servers(s)
    found = await asyncio.gather(*(asyncio.to_thread(health.list_models, url, s.vlm_api_key) for url in allowed.values()))
    return [{"url": shown, "models": models} for shown, models in zip(allowed, found)]


async def _check_models(s: Settings, before: dict, after: dict) -> None:
    """Only offered models: some runtimes download any name they are given."""
    changed = {(after[u], after[m]) for u, m in STAGES if (after[u], after[m]) != (before[u], before[m])}
    for url, model in sorted(changed):
        offered = await asyncio.to_thread(health.list_models, allowed_servers(s)[url], s.vlm_api_key)
        if offered is None:
            raise Invalid(f"server {url} tidak menjawab, jadi model {model} tidak bisa diperiksa")
        if model not in offered:
            raise Invalid(f"model {model} tidak tersedia di server {url}")


async def change(pool, s: Settings, username: str, *, base: int, values: dict | None = None,
                 restore: int | None = None) -> int:
    """Save new values, or those of an earlier version (0: the environment). Returns the new version."""
    row = await store.latest(pool)
    if base != (row["version"] if row else 0):
        raise Conflict(f"pengaturan baru saja diubah oleh {row['created_by']}" if row else "versi awal tidak dikenal")
    if values is None:
        old = await store.get(pool, restore) if restore else None
        if restore and old is None:
            raise Invalid(f"versi {restore} tidak ditemukan")
        values = old["settings"] if old else {}
    now = await effective(pool, s)
    before, after = values_of(now.settings), values_of(apply(s, values))
    if values == (row["settings"] if row else {}) or (before == after and restore is None and not now.problem):
        raise Invalid("tidak ada yang berubah")
    if values:
        await _check_models(s, before, after)
    version = await store.add(pool, base=base, settings=values, username=username, restored_from=restore,
                              changes={k: [before[k], after[k]] for k in EDITABLE if before[k] != after[k]})
    if version is None:
        raise Conflict("pengaturan baru saja diubah oleh admin lain")
    return version


async def request_test(pool, s: Settings, user, page_id: str, values: dict, alive_s: float) -> str:
    """Ask a worker to read one stored page with these values. The page itself is not changed."""
    rec = await review.open_page(pool, user, page_id)
    if rec["photo_deleted_at"]:
        raise Invalid("foto halaman ini sudah dihapus")
    await _check_models(s, values_of((await effective(pool, s)).settings), values_of(apply(s, values)))
    await check_worker(pool, alive_s)
    await store.expire_tests(pool, s.page_timeout_s + 60)
    test_id = await store.add_test(pool, page_id=str(rec["page_id"]), settings=values, username=user["username"])
    if test_id is None:
        raise Conflict(BUSY)
    return test_id


async def check_worker(pool, alive_s: float) -> None:
    if not any(w["online"] and "config_version" in w["config"] for w in await events.workers(pool, alive_s)):
        raise Conflict("tidak ada worker yang bisa menjalankan uji; jalankan atau jalankan ulang worker")


def result_of(test, profile: dict) -> dict:
    """What a finished trial read, in the shape of a page."""
    meta = test["result"]["document_metadata"]
    as_page = {"result": test["result"], "review_reasons": meta["review_reasons"], "status": pages.DONE, "error": None}
    return {"data": review.model_data(as_page, profile), "gate": meta["review_gate"],
            "issues": review.issues_of(as_page), "latency_s": test["result"]["quality"]["latency_s"]}


async def test_view(pool, s: Settings, test_id: uuid.UUID) -> dict | None:
    await store.expire_tests(pool, s.page_timeout_s + 60)
    t = await store.get_test(pool, test_id)
    if t is None or t["page_id"] is None:
        return None
    out = {"test_id": str(t["test_id"]), "page_id": str(t["page_id"]), "status": t["status"], "error": t["error"],
           "settings": t["settings"], "result": None}
    page = await pages.get_page(pool, str(t["page_id"]))
    if t["result"] and page:
        out["result"] = result_of(t, await document_types.of_page(pool, page))
    return out
