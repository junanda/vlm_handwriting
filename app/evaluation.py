"""Accuracy metrics: classification, field exact match (structured fields), CER (free text)."""

import re
from dataclasses import dataclass, field

from rapidfuzz.distance import Levenshtein


def _norm(v) -> str | None:
    if v is None:
        return None
    if isinstance(v, bool):
        return str(v).lower()
    if isinstance(v, (int, float)):
        return f"{float(v):g}"
    s = re.sub(r"\s+", " ", str(v)).strip().casefold()
    return s or None


def flatten(node, prefix="") -> dict[str, object]:
    out: dict[str, object] = {}
    if isinstance(node, dict):
        for k, v in node.items():
            if k in ("field_flags", "confidence"):
                continue
            out.update(flatten(v, f"{prefix}.{k}" if prefix else k))
    elif isinstance(node, list):
        if all(not isinstance(x, (dict, list)) for x in node):
            out[prefix] = ", ".join(str(x) for x in node)  # list of strings (e.g. peserta) -> one text field
        else:
            for i, v in enumerate(node):
                out.update(flatten(v, f"{prefix}[{i}]"))
    else:
        out[prefix] = node
    return out


def _pattern(path: str) -> re.Pattern:
    return re.compile("^" + re.escape(path).replace(r"\[\]", r"\[\d+\]") + "$")


@dataclass
class PageScore:
    classified_ok: bool | None = None
    fields_total: int = 0
    fields_ok: int = 0
    free_text_chars: int = 0
    free_text_edits: int = 0
    all_text_chars: int = 0
    all_text_edits: int = 0
    records_expected: int = 0
    records_predicted: int = 0
    mismatches: list[str] = field(default_factory=list)


def score_page(expected: dict, predicted: dict | None, profile: dict) -> PageScore:
    sc = PageScore()
    predicted = predicted or {}
    sc.classified_ok = expected.get("document_type") == predicted.get("document_type")
    sc.records_expected = len(expected.get("extracted_records") or [])
    sc.records_predicted = len(predicted.get("extracted_records") or [])

    free = [_pattern(p) for p in profile.get("free_text_fields", [])]
    exp_flat = flatten({k: v for k, v in expected.items() if k != "document_type"})
    pred_flat = flatten({k: v for k, v in predicted.items() if k != "document_type"})

    exp_all, pred_all = [], []
    for path, ev in exp_flat.items():
        pv = pred_flat.get(path)
        e, p = _norm(ev), _norm(pv)
        exp_all.append(e or "")
        pred_all.append(p or "")
        if any(rx.match(path) for rx in free):
            sc.free_text_chars += len(e or "")
            sc.free_text_edits += Levenshtein.distance(e or "", p or "")
        else:
            sc.fields_total += 1
            if e == p:
                sc.fields_ok += 1
            else:
                sc.mismatches.append(f"{path}: expected {ev!r}, got {pv!r}")
    exp_text, pred_text = " ".join(exp_all), " ".join(pred_all)
    sc.all_text_chars = len(exp_text)
    sc.all_text_edits = Levenshtein.distance(exp_text, pred_text)
    return sc


def aggregate(scores: list[PageScore]) -> dict:
    n = len(scores)
    if not n:
        return {}
    ft_chars = sum(s.free_text_chars for s in scores)
    at_chars = sum(s.all_text_chars for s in scores)
    fields = sum(s.fields_total for s in scores)
    return {
        "pages": n,
        "classification_acc": sum(bool(s.classified_ok) for s in scores) / n,
        "field_exact_match": sum(s.fields_ok for s in scores) / fields if fields else None,
        "cer_free_text": sum(s.free_text_edits for s in scores) / ft_chars if ft_chars else None,
        "cer_all_text": sum(s.all_text_edits for s in scores) / at_chars if at_chars else None,
        "record_count_match": sum(s.records_expected == s.records_predicted for s in scores) / n,
    }
