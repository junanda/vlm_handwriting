"""Amounts of money. The model copies them as written, because as a JSON number "1.500.000" can arrive as 1.5; the
number is made here. An amount that cannot be read for certain becomes empty with a doubt, never a guess."""

import re

from .validator import Issue

_SIGN = re.compile(r"^(?:rp\.?|idr)|[,.]?[-–—=]+$", re.IGNORECASE)  # "Rp 1.500,-", "Rp. 1.500", "1.500.-"
# Tax codes that receipts print behind an amount, "15.00 SR". Only known ones: "5 jt" and "1.500 rb" are other amounts,
# and a single letter can be a misread digit.
_TAX_CODE = re.compile(r"(?<=\d)(?:SR|ZR|ZRL|ZRE|ES|TX)$")
_DOTS = re.compile(r"(\d{1,3}(?:\.\d{3})+|\d+)(?:,(\d\d))?")  # 1.500.000,50
_COMMAS = re.compile(r"(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d\d))?")  # 1,500,000.50, on some printed invoices


def to_amount(value) -> int | float | None:
    """None when it is not certain which amount is meant: '1.5', '1.5?0.000', '1.500.00', '5 jt'."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        # The model wrote a number after all. A small one with a fraction was probably "55.000".
        if isinstance(value, int) or value.is_integer() and value >= 1000:
            return int(value)
        return value if abs(value) >= 1000 else None
    text = _TAX_CODE.sub("", re.sub(r"\s+", "", str(value)))
    negative = text.startswith("(") and text.endswith(")")
    text = _SIGN.sub("", text[1:-1] if negative else text)
    if text[:1] in ("-", "–"):
        negative, text = True, _SIGN.sub("", text[1:])
    m = _DOTS.fullmatch(text) or _COMMAS.fullmatch(text)
    if not m:
        return None
    whole = int(re.sub(r"\D", "", m[1]))
    amount = round(whole + int(m[2]) / 100, 2) if m[2] and int(m[2]) else whole
    return -amount if negative else amount


def read_amounts(data: dict, profile: dict) -> list[Issue]:
    """Turn the amounts in `data` into numbers. Returns a doubt for each one that could not be read."""
    doubts = []
    head, rows = data.get("header_context"), data.get("extracted_records") or []
    for path in profile.get("money_fields", []):
        parent, key = path.split(".")
        places = [("header_context", head)] if parent == "header_context" else [
            (f"extracted_records[{i}]", r) for i, r in enumerate(rows)]
        for place, node in places:
            if not isinstance(node, dict) or node.get(key) is None:
                continue
            written = node[key]
            empty = isinstance(written, str) and not _SIGN.sub("", written.strip()).strip()  # "Rp", "Rp -"
            node[key] = None if empty else to_amount(written)
            if node[key] is None and not empty:
                doubts.append(Issue(f"{place}.{key}", f"nominal tidak terbaca pasti, tertulis {written!r}", kind="doubt"))
    return doubts
