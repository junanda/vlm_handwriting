"""Rule-based validation per project + review flagging.

Review signals (model self-reported confidence is NOT used):
  1. JSON Schema violations
  2. Business/format rules from the profile (date, regex, range, enum, blood pressure, required) and its sums
  3. '?' characters the model inserted for unreadable characters + field_flags it listed
  4. Low token probability (from logprobs), threshold calibrated on pilot data
"""

import re
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

from jsonschema import Draft202012Validator

LOW_PROB_THRESHOLD = 0.80  # placeholder: calibrate on pilot data (Fase 0/2)


@dataclass
class Issue:
    path: str
    message: str
    severity: str = "error"  # error -> needs review; warning -> shown, doesn't force review
    # doubt: a word/field may be misread (yellow, quick review); rule/schema: the record breaks a project
    # rule; process: the model call itself failed, truncated or looped (both red, full review or re-photo)
    kind: str = "rule"


@dataclass
class ValidationReport:
    issues: list[Issue] = field(default_factory=list)

    @property
    def needs_human_review(self) -> bool:
        return any(i.severity == "error" for i in self.issues)

    @property
    def review_reasons(self) -> list[str]:
        return [f"{i.path}: {i.message}" for i in self.issues if i.severity == "error"]

    @property
    def flagged_paths(self) -> set[str]:
        return {i.path for i in self.issues}


def iter_path(data, path: str):
    """Yield (concrete_path, value) for paths like 'extracted_records[].jam'."""
    parts = path.split(".")

    def walk(node, idx, prefix):
        if idx == len(parts):
            yield prefix, node
            return
        part = parts[idx]
        is_list = part.endswith("[]")
        key = part[:-2] if is_list else part
        if not isinstance(node, dict) or key not in node:
            yield (f"{prefix}.{key}" if prefix else key), None
            return
        child = node[key]
        here = f"{prefix}.{key}" if prefix else key
        if is_list:
            for i, item in enumerate(child or []):
                yield from walk(item, idx + 1, f"{here}[{i}]")
        else:
            yield from walk(child, idx + 1, here)

    yield from walk(data, 0, "")


def _check_rule(rule: dict, value) -> str | None:
    kind = rule["rule"]
    if value is None or value == "" or value == []:
        return "kosong (wajib diisi)" if rule.get("required") or kind == "required" else None
    if kind == "required":
        return None
    sval = str(value)
    if "?" in sval:
        return None  # already flagged as unreadable; don't double-report format errors
    if kind == "date":
        try:
            datetime.strptime(sval, rule.get("format", "%Y-%m-%d"))
        except ValueError:
            return f"format tanggal tidak valid: {sval!r}"
    elif kind == "regex":
        if not re.fullmatch(rule["pattern"], sval):
            return f"format tidak sesuai pola {rule['pattern']}: {sval!r}"
    elif kind == "enum":
        if sval not in rule["values"]:
            return f"nilai di luar daftar {rule['values']}: {sval!r}"
    elif kind == "range":
        try:
            num = float(value)
        except (TypeError, ValueError):
            return f"bukan angka: {sval!r}"
        low, high = rule.get("min"), rule.get("max")
        if (low is not None and num < low) or (high is not None and num > high):
            wanted = f"{low}–{high}" if None not in (low, high) else f"paling kecil {low}" if high is None else f"paling besar {high}"
            return f"di luar batas wajar {wanted}: {num}"
    elif kind == "blood_pressure":
        m = re.fullmatch(r"\s*(\d{2,3})\s*/\s*(\d{2,3})\s*", sval)
        if not m:
            return f"format tekanan darah tidak valid: {sval!r}"
        sys_, dia = int(m.group(1)), int(m.group(2))
        lo_s, hi_s = rule["systolic"]
        lo_d, hi_d = rule["diastolic"]
        if not (lo_s <= sys_ <= hi_s and lo_d <= dia <= hi_d) or dia >= sys_:
            return f"nilai tekanan darah tidak wajar: {sval}"
    return None


SUM_TOLERANCE = 1  # rupiah: totals are often rounded


def _number(value) -> Decimal | None:
    return Decimal(str(value)) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _written(n: Decimal) -> str:
    """1234567.5 -> '1.234.567,5'"""
    text = f"{n:,.2f}".rstrip("0").rstrip(".")
    return text.translate(str.maketrans(",.", ".,"))


def check_sums(data: dict, checks: list[dict], unread: set[str]) -> list[Issue]:
    """The calculations of the document type (domain/document_type.py). One is left out while a number it needs is
    empty, except that an empty cell adds nothing to a column and an empty discount or tax counts as 0. It is always
    left out when an amount in it could not be read: the reviewer fills that in, and the sums are checked again."""
    head = data.get("header_context") if isinstance(data.get("header_context"), dict) else {}
    rows = [(f"extracted_records[{i}]", r) for i, r in enumerate(data.get("extracted_records") or []) if isinstance(r, dict)]
    issues = []

    def compare(path: str, sum_: str, expected: Decimal, stated: Decimal) -> None:
        if abs(expected - stated) > SUM_TOLERANCE:
            issues.append(Issue(path, f"{sum_} = {_written(expected)}, tetapi tertulis {_written(stated)}"))

    for c in checks:
        if c["kind"] == "kali":
            for place, row in rows:
                a, b, stated = (_number(row.get(c[k])) for k in "abc")
                if None not in (a, b, stated):
                    compare(f"{place}.{c['c']}", f"{_written(a)} × {_written(b)}", a * b, stated)
            continue
        path, stated = f"header_context.{c['c']}", _number(head.get(c["c"]))
        if stated is None:
            continue
        if c["kind"] == "jumlah":
            cells = [_number(row.get(c["a"])) for _, row in rows]
            if any(f"{place}.{c['a']}" in unread for place, _ in rows) or all(n is None for n in cells):
                continue
            compare(path, "jumlah semua baris", sum(n for n in cells if n is not None), stated)
        else:
            a = _number(head.get(c["a"]))
            if a is None or any(f"header_context.{c[k]}" in unread for k in "bde" if c.get(k)):
                continue
            less, more, tax = (_number(head.get(c.get(k))) or Decimal(0) for k in "bde")
            parts = [_written(a)] + [f"− {_written(abs(less))}"] * bool(less) + [f"+ {_written(more)}"] * bool(more)
            expected = a - abs(less) + more  # a discount is often written as -15.000
            if tax and abs(expected - stated) > SUM_TOLERANCE:  # not in the prices, so it is added
                parts, expected = [*parts, f"+ {_written(tax)}"], expected + tax
            compare(path, " ".join(parts), expected, stated)
    return issues


def unproven_parts(data: dict, checks: list[dict], unread: set[str]) -> list[Issue]:
    """A doubt for each split of a total (DPP + PPN = total) that only adds up because the part to add is empty or 0 and
    the other part equals the total: that is also what a missed tax with the total copied into DPP looks like. Only for
    a total that another check calculates too. Where "subtotal + PPN" is the only one, an empty PPN is normal."""
    head = data.get("header_context") if isinstance(data.get("header_context"), dict) else {}
    totals = [c for c in checks if c["kind"] == "total"]
    issues = []
    for c in totals:
        if not c.get("d") or c.get("b") or not any(o is not c and o["c"] == c["c"] for o in totals):
            continue
        path, a, stated = f"header_context.{c['d']}", _number(head.get(c["a"])), _number(head.get(c["c"]))
        if (path not in unread and not _number(head.get(c["d"])) and a and stated is not None
                and abs(a - stated) <= SUM_TOLERANCE):
            issues.append(Issue(path, "kosong atau 0, mungkin terlewat; cocokkan dengan foto", kind="doubt"))
    return issues


def _walk_strings(node, prefix=""):
    if isinstance(node, dict):
        for k, v in node.items():
            if k != "field_flags":
                yield from _walk_strings(v, f"{prefix}.{k}" if prefix else k)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _walk_strings(v, f"{prefix}[{i}]")
    elif isinstance(node, str):
        yield prefix, node


def validate(data: dict, profile: dict, mean_token_prob: float | None = None,
             unread: set[str] = frozenset()) -> ValidationReport:
    """unread: paths that are empty because the writing could not be read. The caller reports those."""
    report = ValidationReport()

    for err in Draft202012Validator(profile["output_schema"]).iter_errors(data):
        loc = ".".join(str(p) for p in err.absolute_path) or "(root)"
        report.issues.append(Issue(loc, f"skema: {err.message}", kind="schema"))

    for rule in profile.get("validation_rules", []):
        for path, value in iter_path(data, rule["path"]):
            msg = _check_rule(rule, value)
            if msg and path not in unread:
                report.issues.append(Issue(path, msg, rule.get("severity", "error")))

    report.issues.extend(check_sums(data, profile.get("checks", []), unread))

    for path, text in _walk_strings(data):
        if "?" in text:
            report.issues.append(Issue(path, f"karakter tidak terbaca: {text!r}", kind="doubt"))

    for i, rec in enumerate(data.get("extracted_records") or []):
        for name in (rec.get("field_flags") or []) if isinstance(rec, dict) else []:
            path = f"extracted_records[{i}].{name}"
            if path not in report.flagged_paths:
                report.issues.append(Issue(path, "ditandai model sebagai ragu", kind="doubt"))

    if mean_token_prob is not None and mean_token_prob < LOW_PROB_THRESHOLD:
        report.issues.append(Issue("(halaman)", f"keyakinan token rendah ({mean_token_prob:.2f})", kind="doubt"))

    return report


def review_gate(issues: list[Issue]) -> str:
    """HITL gate (brief D.4a / web report 05): green = auto-accept, yellow = quick review of the
    highlighted fields, red = full review or re-photo."""
    errors = [i for i in issues if i.severity == "error"]
    if not errors:
        return "green"
    return "yellow" if all(i.kind == "doubt" for i in errors) else "red"


def diff_leaves(a, b, prefix="") -> list[str]:
    """Paths whose values differ between two extractions (for self-consistency)."""
    if isinstance(a, dict) and isinstance(b, dict):
        out = []
        for k in set(a) | set(b):
            if k == "field_flags":
                continue
            out += diff_leaves(a.get(k), b.get(k), f"{prefix}.{k}" if prefix else k)
        return out
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return [f"{prefix} (jumlah baris {len(a)} vs {len(b)})"]
        out = []
        for i, (x, y) in enumerate(zip(a, b)):
            out += diff_leaves(x, y, f"{prefix}[{i}]")
        return out
    return [] if comparable(a) == comparable(b) else [prefix]


def comparable(v) -> str | None:
    if v is None:
        return None
    if isinstance(v, float) and v.is_integer():
        v = int(v)  # 58.0 and 58 are the same reading
    return re.sub(r"\s+", " ", str(v)).strip().casefold()
