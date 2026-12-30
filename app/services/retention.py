"""Photo retention job (brief §1.5, §3.2, C.2-R11 item 6). Run daily from a systemd timer.

    uv run python -m app.entrypoints.retention_cli --dry-run   list what would be deleted
    uv run python -m app.entrypoints.retention_cli             delete

A photo is deleted when its page no longer needs it:
  - a reviewer approved it or asked for a new photo, and that was PHOTO_RETENTION_DAYS ago, or
  - it was green, not picked for the spot check, and finished PHOTO_RETENTION_DAYS ago.
Pages still waiting for a reviewer (yellow, red, failed, sampled green) keep their photo.
A profile's "photo_retention_days" overrides the default; null keeps that project's photos.

The page row, the extracted data and the photo's sha256 stay. Every deletion is an audit log entry.
Only files inside UPLOAD_DIR are ever removed.

Trials from the dashboard go after TEST_KEEP_DAYS, with the photos sent for them.
"""

import logging
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ..adapters.db import document_types, events, model_config, pages
from ..adapters.uploads import Uploads
from ..config import Settings
from ..domain.sampling import sample_below
from .model_config import TEST_KEEP_DAYS

log = logging.getLogger("ocr.retention")
ACTOR = "retention"
BATCH = 1000
TMP_MAX_AGE_S = 24 * 3600


@dataclass
class Report:
    deleted: int = 0
    already_gone: int = 0
    refused: int = 0
    freed_bytes: int = 0
    tmp_removed: int = 0
    events_removed: int = 0
    trial_photos: int = 0


def days_for(profile: dict | None, default: float | None) -> float | None:
    if profile is None:
        return None  # unknown document type: keep the photo rather than guess
    return profile.get("photo_retention_days", default)  # an explicit null keeps the photos


async def due(pool, s: Settings, now: datetime | None = None) -> list[dict]:
    """Pages whose photo can go, oldest first."""
    now = now or datetime.now(timezone.utc)
    profiles = await document_types.latest(pool)
    rows = await pages.decided_photos(pool, sample_below(s.review_sample_pct))
    out = []
    for r in rows:
        days = days_for(profiles.get(r["profile"]), s.photo_retention_days)
        if days is None or r["decided_at"] is None or r["decided_at"] > now - timedelta(days=days):
            continue
        reason = f"review:{r['review_status']}" if r["review_status"] else "green_auto"
        out.append(dict(r) | {"reason": reason, "days": days})
        if len(out) >= BATCH:
            break
    return out


def _inside(path: Path, root: Path) -> bool:
    try:
        return path.resolve().is_relative_to(root.resolve())
    except OSError:
        return False


async def _remove_trial_photos(pool, s: Settings) -> int:
    """Before their rows, so a crash in between leaves nothing behind. Files without a row go by their own age."""
    old = {Path(p) for p in await model_config.old_test_photos(pool, TEST_KEEP_DAYS)}
    cutoff, removed = time.time() - TEST_KEEP_DAYS * 86400, 0
    if s.trial_dir.is_dir():
        old |= {p for p in s.trial_dir.iterdir() if p.stat().st_mtime < cutoff}
    for path in old:
        if not _inside(path, s.trial_dir):
            log.error("refusing trial photo %s: outside %s", path, s.trial_dir)
        elif path.exists():
            path.unlink()
            removed += 1
    return removed


async def run(pool, s: Settings, dry_run: bool = False, now: datetime | None = None) -> Report:
    rep = Report()
    for page in await due(pool, s, now):
        path = Path(page["path"])
        if not _inside(path, s.upload_dir):
            log.error("refusing %s: %s is outside UPLOAD_DIR", page["page_id"], path)
            rep.refused += 1
            continue
        if dry_run:
            log.info("would delete %s (%s, %s, %g days)", path.name, page["profile"], page["reason"], page["days"])
            rep.deleted += 1
            continue
        try:
            size = path.stat().st_size
            path.unlink()
            rep.deleted += 1
            rep.freed_bytes += size
        except FileNotFoundError:
            # Deleted earlier but not recorded (crash between unlink and the update): record it now.
            rep.already_gone += 1
        await pages.record_photo_deleted(pool, page["page_id"], actor=ACTOR, detail={
            "reason": page["reason"], "retention_days": page["days"], "sha256": page["sha256"]})

    if not dry_run:
        cutoff = time.time() - TMP_MAX_AGE_S
        for tmp in s.upload_dir.glob(".tmp-*"):
            try:
                if tmp.stat().st_mtime < cutoff:
                    tmp.unlink()
                    rep.tmp_removed += 1
            except FileNotFoundError:
                pass
        if (s.upload_dir / ".tus").is_dir():
            Uploads(s).expire()
        rep.trial_photos = await _remove_trial_photos(pool, s)
        await model_config.purge_tests(pool, TEST_KEEP_DAYS)
        if s.events_retention_days is not None:
            rep.events_removed = await events.purge(pool, s.events_retention_days)
    return rep
