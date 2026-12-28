"""Unfinished resumable uploads on disk: <page_id>.part holds the bytes, <page_id>.json the details.

They live in UPLOAD_DIR/.tus and are removed after TUS_EXPIRE_H.
"""

import json
import time
from pathlib import Path

from ..config import Settings


class Uploads:
    def __init__(self, s: Settings):
        self.s = s
        self.dir = s.upload_dir / ".tus"

    def part(self, pid: str) -> Path:
        return self.dir / f"{pid}.part"

    def info_path(self, pid: str) -> Path:
        return self.dir / f"{pid}.json"

    def info(self, pid: str) -> dict | None:
        try:
            return json.loads(self.info_path(pid).read_text())
        except FileNotFoundError:
            return None

    def save(self, pid: str, info: dict) -> None:
        tmp = self.info_path(pid).with_suffix(".json.tmp")
        tmp.write_text(json.dumps(info))
        tmp.replace(self.info_path(pid))

    def offset(self, pid: str, info: dict) -> int:
        if info.get("page_id"):
            return info["length"]
        try:
            return self.part(pid).stat().st_size
        except FileNotFoundError:
            return 0

    def remove(self, pid: str) -> None:
        self.part(pid).unlink(missing_ok=True)
        self.info_path(pid).unlink(missing_ok=True)

    def expire(self) -> None:
        cutoff = time.time() - self.s.tus_expire_h * 3600
        for p in self.dir.glob("*.json"):
            try:
                if json.loads(p.read_text())["created"] < cutoff:
                    self.remove(p.stem)
            except (OSError, ValueError, KeyError):
                continue
