"""Command for the photo retention job; the rules are in services/retention.py."""

import argparse
import asyncio
import logging
import sys

from ..adapters.db.connection import connect
from ..config import get_settings
from ..services import retention

log = logging.getLogger("ocr.retention")


async def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m app.entrypoints.retention_cli")
    ap.add_argument("--dry-run", action="store_true", help="tampilkan saja, jangan hapus")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    s = get_settings()
    pool = await connect(s.database_url, s.schemas_dir)
    try:
        rep = await retention.run(pool, s, dry_run=args.dry_run)
    finally:
        await pool.close()
    verb = "akan dihapus" if args.dry_run else "dihapus"
    log.info("%d foto %s, %d sudah tidak ada, %d ditolak (di luar UPLOAD_DIR), %.1f MB dikosongkan, %d file sementara, "
             "%d kejadian proses, %d foto uji",
             rep.deleted, verb, rep.already_gone, rep.refused, rep.freed_bytes / 1048576, rep.tmp_removed, rep.events_removed,
             rep.trial_photos)
    return 1 if rep.refused else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
