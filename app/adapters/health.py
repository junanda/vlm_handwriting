"""Reachability of the model servers and free disk space."""

import shutil
import urllib.error
import urllib.request
from pathlib import Path


def model_server(base_url: str, api_key: str, timeout_s: float = 3) -> bool:
    """Does the server answer at all? Lists the models; nothing is generated."""
    req = urllib.request.Request(base_url.rstrip("/") + "/models", headers={"Authorization": f"Bearer {api_key}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout_s):
            return True
    except urllib.error.HTTPError as e:
        return e.code < 500
    except (OSError, ValueError):
        return False


def disk_free(path: Path) -> dict:
    total, _, free = shutil.disk_usage(path)
    return {"free_bytes": free, "total_bytes": total, "free_pct": round(100 * free / total, 1)}
