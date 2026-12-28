"""Reachability of the model servers, the models they offer, and free disk space."""

import base64
import http.client
import json
import shutil
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import unquote, urlsplit


def _models_request(base_url: str, api_key: str) -> urllib.request.Request:
    u = urlsplit(base_url)
    login, _, host = u.netloc.rpartition("@")
    # urllib does not accept a login in the address; send it the way httpx does for the model calls.
    auth = f"Basic {base64.b64encode(unquote(login).encode()).decode()}" if login else f"Bearer {api_key}"
    return urllib.request.Request(f"{u.scheme}://{host}{u.path.rstrip('/')}/models", headers={"Authorization": auth})


def list_models(base_url: str, api_key: str, timeout_s: float = 3) -> list[str] | None:
    """Names of the models the server offers; None when it gives no usable answer."""
    try:
        with urllib.request.urlopen(_models_request(base_url, api_key), timeout=timeout_s) as r:
            return sorted({m["id"] for m in json.load(r)["data"]})
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
        return None


def model_server(base_url: str, api_key: str, timeout_s: float = 3) -> bool:
    """Does the server answer at all? Lists the models; nothing is generated."""
    try:
        with urllib.request.urlopen(_models_request(base_url, api_key), timeout=timeout_s):
            return True
    except urllib.error.HTTPError as e:
        return e.code < 500
    except (OSError, ValueError, http.client.HTTPException):
        return False


def disk_free(path: Path) -> dict:
    total, _, free = shutil.disk_usage(path)
    return {"free_bytes": free, "total_bytes": total, "free_pct": round(100 * free / total, 1)}
