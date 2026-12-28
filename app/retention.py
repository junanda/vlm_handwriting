"""Photo retention job (brief §1.5, §3.2, C.2-R11 item 6). Run daily from a systemd timer.

    uv run python -m app.retention --dry-run   list what would be deleted
    uv run python -m app.retention             delete

A photo is deleted when its page no longer needs it:
  - a reviewer approved it or asked for a new photo, and that was PHOTO_RETENTION_DAYS ago, or
  - it was green, not picked for the spot check, and finished PHOTO_RETENTION_DAYS ago.
Pages still waiting for a reviewer (yellow, red, failed, sampled green) keep their photo.
A profile's "photo_retention_days" overrides the default; null keeps that project's photos.

The page row, the extracted data and the photo's sha256 stay. Every deletion is an audit log entry.
Only files inside UPLOAD_DIR are ever removed.
"""

import argparse
import asyncio
import logging
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import audit, store
from .config import Settings, get_settings
from .review_store import sample_below, sample_sql
from .schema_registry import load_profiles
from .uploads import Uploads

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


def days_for(profile: dict | None, default: float | None) -> float | None:
    if profile is None:
        return None  # profile file removed: keep the photo rather than guess
    return profile.get("photo_retention_days", default)  # an explicit null keeps the photos


async def due(pool, s: Settings, now: datetime | None = None) -> list[dict]:
    """Pages whose photo can go, oldest first."""
    now = now or datetime.now(timezone.utc)
    profiles = load_profiles(s.schemas_dir)
    rows = await pool.fetch(
        f"""SELECT p.page_id, p.profile, p.path, p.sha256, p.review_status, p.gate,
                   COALESCE(p.reviewed_at, p.finished_at) AS decided_at
            FROM pages p
            WHERE p.photo_deleted_at IS NULL AND p.status IN ('done', 'failed')
              AND (p.review_status IS NOT NULL
                   OR (p.status = 'done' AND p.gate = 'green' AND NOT {sample_sql("p", "$1")}))
            ORDER BY decided_at""", sample_below(s.review_sample_pct))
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
        async with pool.acquire() as conn, conn.transaction():
            await conn.execute("UPDATE pages SET photo_deleted_at = now() WHERE page_id = $1", page["page_id"])
            await audit.record(conn, ACTOR, "photo_delete", page["page_id"], {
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
    return rep


async def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m app.retention")
    ap.add_argument("--dry-run", action="store_true", help="tampilkan saja, jangan hapus")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    s = get_settings()
    pool = await store.connect(s.database_url)
    try:
        rep = await run(pool, s, dry_run=args.dry_run)
    finally:
        await pool.close()
    verb = "akan dihapus" if args.dry_run else "dihapus"
    log.info("%d foto %s, %d sudah tidak ada, %d ditolak (di luar UPLOAD_DIR), %.1f MB dikosongkan, %d file sementara",
             rep.deleted, verb, rep.already_gone, rep.refused, rep.freed_bytes / 1048576, rep.tmp_removed)
    return 1 if rep.refused else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
