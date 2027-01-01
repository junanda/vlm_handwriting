"""End-to-end processing of one page: extract -> normalize -> validate -> envelope."""

import hashlib
import re
import time
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime, timezone

from ..config import Settings, get_settings
from ..domain.confidence import word_confidences
from ..domain.events import ERROR, INFO, Note, kind_of, no_note
from ..domain.money import read_amounts
from ..domain.normalize import normalize
from ..domain.reading import CallResult, PageReader
from ..domain.validator import Issue, diff_leaves, review_gate, unproven_parts, validate

ENVELOPE_VERSION = "2.0"
MakeReader = Callable[[Settings], PageReader]  # called once per model server


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _needs_rows(profile: dict) -> bool:
    return any(r["path"].startswith("extracted_records[]") and (r["rule"] == "required" or r.get("required"))
               for r in profile.get("validation_rules", []))


def build_envelope(image_path: str, profile: dict, data: dict, calls: list[CallResult], model: str,
                   extra_issues: list[Issue] | None = None, pipeline: str = "pola1",
                   ocr_text: str | None = None, ocr_quality: dict | None = None,
                   unread: list[Issue] | None = None) -> dict:
    """unread: a doubt for each amount in `data` that is empty because it could not be read."""
    primary = calls[0] if calls else None
    mean_prob = primary.mean_token_prob if primary else None
    unread_paths = {i.path for i in unread or []}
    report = validate(data, profile, mean_prob, unread=unread_paths)
    report.issues.extend([*(unread or []), *(extra_issues or [])])
    # Here and not in validate(): a reviewer may approve an invoice without tax.
    report.issues.extend(unproven_parts(data, profile.get("checks", []), unread_paths))
    # Rules on rows say nothing when there are no rows, and a missed table must not pass as green. Only a doubt about the
    # reading: a reviewer may approve a page without rows.
    if primary and primary.data is not None and not data.get("extracted_records") and _needs_rows(profile):
        report.issues.append(Issue("extracted_records", "tidak ada baris tabel yang terbaca", kind="doubt"))
    for c in calls:
        if c.error:
            report.issues.append(Issue("(proses)", c.error, kind="process"))
    return {
        "envelope_version": ENVELOPE_VERSION,
        "project_id": profile["project_id"],
        "schema_version": profile["schema_version"],
        "model": model,
        "pipeline": pipeline,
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
        **({"ocr_text": ocr_text} if ocr_text is not None else {}),
        "quality": {
            "mean_token_prob": round(mean_prob, 4) if mean_prob is not None else None,
            "min_token_prob": round(primary.min_token_prob, 4) if primary and primary.min_token_prob is not None else None,
            "latency_s": round(sum(c.latency_s for c in calls), 2),
            "completion_tokens": sum(c.completion_tokens or 0 for c in calls),
            "warnings": [f"{i.path}: {i.message}" for i in report.issues if i.severity == "warning"],
            # Runtime unreachable / overloaded: the queue retries the page instead of sending it to review.
            "retryable": any(c.transient for c in calls),
            **(ocr_quality or {}),
        },
    }


def _noted(note: Note, stage: str, call: CallResult) -> CallResult:
    note(stage, call.latency_s, ERROR if call.error else INFO, kind_of(call.error))
    return call


def _checked(note: Note, *args, **kwargs) -> dict:
    """build_envelope runs the project's rules; noted as its own step."""
    start = time.monotonic()
    envelope = build_envelope(*args, **kwargs)
    note("validate", round(time.monotonic() - start, 3))
    return envelope


def process_page(image_path: str, profile: dict, settings: Settings | None = None, note: Note = no_note, *,
                 make_reader: MakeReader) -> dict:
    """note(stage, duration_s, level, message) is called after each step, from the calling thread."""
    s = settings or get_settings()
    mode = profile.get("pipeline") or s.pipeline_mode
    if mode == "pola2":
        return pola2(image_path, profile, s, make_reader, note)
    if mode != "pola1":
        raise ValueError(f"PIPELINE_MODE harus pola1 atau pola2, bukan {mode!r}")
    return pola1(image_path, profile, s, make_reader, note=note)


def _differences(data: dict, other: dict, profile: dict) -> list[str]:
    """Fields another reading of the same page gives differently."""
    other = normalize(other, profile)
    read_amounts(other, profile)
    return diff_leaves(data, other)


def pola1(image_path: str, profile: dict, s: Settings, make_reader: MakeReader,
          extra: list[Issue] | None = None, note: Note = no_note) -> dict:
    """End-to-end VLM. Runs a second pass at a lower resolution when the profile asks for
    self-consistency (e.g. health records) and flags fields that disagree."""
    client = make_reader(s)
    first = _noted(note, "read", client.extract_vlm(image_path, profile))
    data = normalize(first.data, profile)
    unread = read_amounts(data, profile)
    calls, extra = [first], list(extra or [])
    if profile.get("self_consistency") and first.data is not None and not first.error:
        second = _noted(note, "compare", client.extract_vlm(image_path, profile, max_side=int(s.img_max_side * 0.8)))
        calls.append(second)
        if second.data is not None:
            for path in _differences(data, second.data, profile):
                extra.append(Issue(path, "hasil dua kali pembacaan berbeda", kind="doubt"))
    return _checked(note, image_path, profile, data, calls, s.vlm_model, extra, unread=unread)


def doubtful_words(data: dict, words: list[tuple[str, float]], threshold: float) -> list[Issue]:
    """One doubt per field whose text contains an OCR word read with low confidence."""
    low: dict[str, float] = {}
    for w, p in words:
        if p < threshold and (len(w) > 1 or w.isdigit()):
            low[w] = min(p, low.get(w, 1.0))
    if not low:
        return []
    issues = []
    for path, text in _string_leaves(data):
        value = text.strip().lower()
        # Short words ("12", "ok") appear inside many values, dates included: only match them whole.
        found = sorted({w for w in re.findall(r"[^\W_]+", value) if w in low and (len(w) > 2 or w == value)})
        if found:
            listed = ", ".join(f"'{w}' ({low[w]:.2f})" for w in found)
            issues.append(Issue(path, f"OCR ragu membaca {listed}", kind="doubt"))
    return issues


def _string_leaves(node, prefix=""):
    if isinstance(node, dict):
        for k, v in node.items():
            if k != "field_flags":
                yield from _string_leaves(v, f"{prefix}.{k}" if prefix else k)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _string_leaves(v, f"{prefix}[{i}]")
    elif node is not None and not isinstance(node, bool):
        yield prefix, str(node)


def pola2(image_path: str, profile: dict, s: Settings, make_reader: MakeReader, note: Note = no_note) -> dict:
    """Two stages: OCR_MODEL transcribes the page, VLM_MODEL maps the text to the schema (text only, as
    measured in Fase 0). Review signals: OCR words under OCR_WORD_CONF, and for self-consistency
    profiles a direct VLM reading of the image compared field by field (a second model, not a rerun)."""
    ocr = _noted(note, "ocr", make_reader(replace(s, vlm_base_url=s.ocr_base_url)).ocr_text(
        image_path, s.ocr_model, max_side=s.ocr_max_side, prompt=s.ocr_prompt))
    if ocr.error or not ocr.content.strip():
        if ocr.transient:
            # The OCR server is down: let the queue retry the page instead of reading it another way.
            return build_envelope(image_path, profile, {}, [ocr], s.ocr_model, pipeline="pola2")
        why = ocr.error or "OCR tidak menghasilkan teks"
        fallback = Issue("(proses)", f"tahap OCR gagal ({why}); halaman dibaca dengan Pola 1", severity="warning")
        return pola1(image_path, profile, s, make_reader, extra=[fallback], note=note)

    client = make_reader(s)
    mapped = _noted(note, "map", client.map_text(ocr.content, profile, s.vlm_model))
    data = normalize(mapped.data, profile)
    calls = [ocr, mapped]
    words = word_confidences(ocr.content, ocr.token_logprobs)
    extra = doubtful_words(data, words, s.ocr_word_conf)  # before "1.500.000" becomes a number, which OCR never wrote
    unread = read_amounts(data, profile)
    ocr_quality = {"ocr_confidence": round(sum(p for _, p in words) / len(words), 4) if words else None,
                   "ocr_doubts": len(extra)}  # fields holding a word under the limit
    if profile.get("self_consistency") and mapped.data is not None and not mapped.error:
        direct = _noted(note, "compare", client.extract_vlm(image_path, profile))
        calls.append(direct)
        if direct.data is not None:
            for path in _differences(data, direct.data, profile):
                extra.append(Issue(path, "OCR dan pembacaan langsung berbeda", kind="doubt"))
    return _checked(note, image_path, profile, data, calls, f"{s.ocr_model} + {s.vlm_model}", extra,
                    pipeline="pola2", ocr_text=ocr.content, ocr_quality=ocr_quality, unread=unread)
