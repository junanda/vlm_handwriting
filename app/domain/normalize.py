"""Deterministic clean-up of model output: missing keys, document type and dates."""

import json
import re
from datetime import date

_DMY = re.compile(r"^\s*(\d{1,2})\s*[/.\-]\s*(\d{1,2})\s*[/.\-]\s*(\d{2}|\d{4})\s*$")


def to_iso_date(value):
    """'23/12/2026', '23-12-26', '23.12.2026' -> '2026-12-23'. Indonesian order is day/month/year.
    Models often copy the date as written despite the prompt, so this is done in code."""
    if not isinstance(value, str):
        return value
    m = _DMY.match(value)
    if not m:
        return value
    d, mth, y = int(m.group(1)), int(m.group(2)), m.group(3)
    year = int(y) + 2000 if len(y) == 2 else int(y)
    try:
        return date(year, mth, d).isoformat()
    except ValueError:
        return value  # leave it; the validator will flag it


def _normalize_dates(data: dict, profile: dict) -> None:
    for rule in profile.get("validation_rules", []):
        if rule["rule"] != "date":
            continue
        *parents, leaf = rule["path"].split(".")
        nodes = [data]
        for part in parents:
            key = part.removesuffix("[]")
            nxt = []
            for n in nodes:
                child = n.get(key) if isinstance(n, dict) else None
                if part.endswith("[]"):
                    nxt += [c for c in (child or []) if isinstance(c, dict)]
                elif isinstance(child, dict):
                    nxt.append(child)
            nodes = nxt
        for n in nodes:
            if leaf in n:
                n[leaf] = to_iso_date(n[leaf])


def normalize(data: dict, profile: dict) -> dict:
    """Fill gaps that some models/modes leave (e.g. GLM-OCR IE has no field_flags)
    and normalize formats deterministically (dates)."""
    data = json.loads(json.dumps(data or {}))  # deep copy
    allowed = profile["allowed_document_types"]
    if data.get("document_type") not in allowed:
        data["document_type"] = None
    data.setdefault("page_number_detected", None)
    data.setdefault("header_context", {})
    recs = data.get("extracted_records") or []
    data["extracted_records"] = [dict(r, field_flags=r.get("field_flags") or []) for r in recs if isinstance(r, dict)]
    _normalize_dates(data, profile)
    return data
