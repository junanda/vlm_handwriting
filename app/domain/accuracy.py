"""How much of what the model read a reviewer left as it was."""

from .validator import comparable


def compare(read: dict, reviewed: dict) -> tuple[int, int]:
    """(fields read right, all fields) of one approved page. A field empty on both sides does not count."""
    header = _pair(_values(read.get("header_context")), _values(reviewed.get("header_context")))
    rows = _rows([_values(r) for r in read.get("extracted_records") or []],
                 [_values(r) for r in reviewed.get("extracted_records") or []])
    return header[0] + rows[0], header[1] + rows[1]


def _values(node, prefix: str = "") -> dict[str, str]:
    if isinstance(node, dict):
        return {path: v for k, child in node.items() if k != "field_flags"
                for path, v in _values(child, f"{prefix}.{k}").items()}
    if isinstance(node, list):
        node = ", ".join(str(v) for v in node)  # e.g. the people at a meeting: one field on the form
    value = comparable(node)
    return {prefix: value} if value else {}


def _pair(a: dict, b: dict) -> tuple[int, int]:
    return sum(a[k] == b[k] for k in a.keys() & b.keys()), len(a.keys() | b.keys())


def _rows(a: list[dict], b: list[dict]) -> tuple[int, int]:
    """Rows pair up by position. When the reviewer added or removed some, by the order-keeping pairing that
    agrees most, so one missing row does not make every row after it wrong."""
    if len(a) == len(b):
        pairs = [_pair(x, y) for x, y in zip(a, b)]
        return sum(p[0] for p in pairs), sum(p[1] for p in pairs)
    if a and b and a[0] == b[0]:  # untouched rows at the start need no search
        same = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
        right, total = _rows(a[same:], b[same:])
        untouched = sum(map(len, a[:same]))
        return untouched + right, untouched + total
    # best[j]: (right, -all) for the rows of `a` so far against b[:j]; a row without a partner is all wrong.
    best = [(0, 0)]
    for y in b:
        best.append((best[-1][0], best[-1][1] - len(y)))
    for x in a:
        above, best = best, [(best[0][0], best[0][1] - len(x))]
        for j, y in enumerate(b):
            right, total = _pair(x, y)
            best.append(max((above[j][0] + right, above[j][1] - total),
                            (above[j + 1][0], above[j + 1][1] - len(x)),
                            (best[j][0], best[j][1] - len(y))))
    return best[-1][0], -best[-1][1]
