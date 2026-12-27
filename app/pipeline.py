"""End-to-end processing of one page: extract -> normalize -> validate -> envelope."""

import hashlib
import json
import re
from datetime import date, datetime, timezone

from .config import Settings, get_settings
from .extractor import CallResult, VLMClient
from .schema_registry import get_profile
from .validator import Issue, diff_leaves, review_gate, validate

ENVELOPE_VERSION = "2.0"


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


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def build_envelope(image_path: str, profile: dict, data: dict, calls: list[CallResult], model: str,
                   extra_issues: list[Issue] | None = None) -> dict:
    primary = calls[0] if calls else None
    mean_prob = primary.mean_token_prob if primary else None
    report = validate(data, profile, mean_prob)
    report.issues.extend(extra_issues or [])
    for c in calls:
        if c.error:
            report.issues.append(Issue("(proses)", c.error, kind="process"))
    return {
        "envelope_version": ENVELOPE_VERSION,
        "project_id": profile["project_id"],
        "schema_version": profile["schema_version"],
        "model": model,
        "processed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source_image_sha256": sha256_file(image_path),
        "document_metadata": {
            "document_type": data.get("document_type"),
            "page_number_detected": data.get("page_number_detected"),
            "needs_human_review": report.needs_human_review,
            "review_gate": review_gate(report.issues),
            "review_reasons": report.review_reasons,
        },
        "header_context": data.get("header_context"),
        "extracted_records": data.get("extracted_records"),
        "quality": {
            "mean_token_prob": round(mean_prob, 4) if mean_prob is not None else None,
            "min_token_prob": round(primary.min_token_prob, 4) if primary and primary.min_token_prob is not None else None,
            "latency_s": round(sum(c.latency_s for c in calls), 2),
            "completion_tokens": sum(c.completion_tokens or 0 for c in calls),
            "warnings": [f"{i.path}: {i.message}" for i in report.issues if i.severity == "warning"],
            # Runtime unreachable / overloaded: the queue retries the page instead of sending it to review.
            "retryable": any(c.transient for c in calls),
        },
    }


def process_page(image_path: str, profile_name: str, settings: Settings | None = None) -> dict:
    """Pola 1 (end-to-end VLM). Runs a second pass at a lower resolution when the profile
    asks for self-consistency (e.g. health records) and flags fields that disagree."""
    s = settings or get_settings()
    profile = get_profile(profile_name)
    client = VLMClient(s)
    first = client.extract_vlm(image_path, profile)
    data = normalize(first.data, profile)
    calls, extra = [first], []
    if profile.get("self_consistency") and first.data is not None:
        second = client.extract_vlm(image_path, profile, max_side=int(s.img_max_side * 0.8))
        calls.append(second)
        if second.data is not None:
            for path in diff_leaves(data, normalize(second.data, profile)):
                extra.append(Issue(path, "hasil dua kali pembacaan berbeda", kind="doubt"))
    return build_envelope(image_path, profile, data, calls, s.vlm_model, extra)
