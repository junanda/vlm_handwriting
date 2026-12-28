"""Rule-based validation per project + review flagging.

Review signals (model self-reported confidence is NOT used):
  1. JSON Schema violations
  2. Business/format rules from the profile (date, regex, range, enum, blood pressure, required)
  3. '?' characters the model inserted for unreadable characters + field_flags it listed
  4. Low token probability (from logprobs), threshold calibrated on pilot data
"""

import re
from dataclasses import dataclass, field
from datetime import datetime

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
    if value is None or value == "":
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
        if not rule["min"] <= num <= rule["max"]:
            return f"di luar batas wajar {rule['min']}–{rule['max']}: {num}"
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


def validate(data: dict, profile: dict, mean_token_prob: float | None = None) -> ValidationReport:
    report = ValidationReport()

    for err in Draft202012Validator(profile["output_schema"]).iter_errors(data):
        loc = ".".join(str(p) for p in err.absolute_path) or "(root)"
        report.issues.append(Issue(loc, f"skema: {err.message}", kind="schema"))

    for rule in profile.get("validation_rules", []):
        for path, value in iter_path(data, rule["path"]):
            msg = _check_rule(rule, value)
            if msg:
                report.issues.append(Issue(path, msg, rule.get("severity", "error")))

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
    return [] if _comparable(a) == _comparable(b) else [prefix]


def _comparable(v) -> str | None:
    if v is None:
        return None
    if isinstance(v, float) and v.is_integer():
        v = int(v)  # 58.0 and 58 are the same reading
    return re.sub(r"\s+", " ", str(v)).strip().casefold()
