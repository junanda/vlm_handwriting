"""Where on the photo each field was read.

The model only reports the writing it sees, with a box around each piece. It is not told which values to look for:
asked for a value, it invents a place in the table even when the text is not there. Matching the pieces to the
fields happens here, by text and by the order of the rows, so a value that is not on the page gets no box.

Boxes are [x1, y1, x2, y2] from 0 to 1 on the photo turned upright (EXIF), as the model and the reviewer see it.
"""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from difflib import SequenceMatcher
from statistics import median

SCALE = 1000  # models answer in thousandths of the image
GOOD = 0.62  # similarity from which a piece of writing is taken for the value
SHORT = 3  # a value this short must match exactly
ROW_LINES = 8  # lines of writing one record may span
MONTHS = ("januari februari maret april mei juni juli agustus september oktober november desember").split()
_PIECE = re.compile(r'"bbox_2d"\s*:\s*\[\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\]\s*,\s*"text_content"\s*:\s*("(?:[^"\\]|\\.)*")')

Box = tuple[float, float, float, float]


@dataclass(frozen=True)
class Piece:
    """One piece of writing found on the photo."""
    box: Box
    text: str

    @property
    def middle(self) -> tuple[float, float]:
        return (self.box[0] + self.box[2]) / 2, (self.box[1] + self.box[3]) / 2


@dataclass(frozen=True)
class Target:
    path: str
    field: str
    text: str
    row: int | None = None  # index in extracted_records


@dataclass(frozen=True)
class Match:
    score: float
    piece: int
    span: tuple[float, float] = (0.0, 1.0)  # part of the piece's width that holds the value


def pieces(answer: str) -> list[Piece]:
    """Reads the pairs one by one, so an answer that was cut off still counts."""
    found = []
    for *corners, text in _PIECE.findall(answer):
        x1, y1, x2, y2 = (int(c) / SCALE for c in corners)
        try:
            words = json.loads(text).strip()
        except ValueError:
            continue
        if words and x1 < x2 <= 1 and y1 < y2 <= 1:
            found.append(Piece((x1, y1, x2, y2), words))
    return list(dict.fromkeys(found))


def _text(value, schema: dict) -> str:
    """Empty when the page does not show the value as text: ticks, signatures, categories chosen by the model."""
    if value is None or isinstance(value, bool) or schema.get("enum"):
        return ""
    if isinstance(value, list):
        return ", ".join(str(v) for v in value if v is not None).strip()
    return "" if isinstance(value, dict) else str(value).strip()


def targets(data: dict, schema: dict) -> list[Target]:
    """The fields that have text on the page."""
    props = schema["properties"]
    found = []
    head = data.get("header_context") or {}
    for key, sub in props.get("header_context", {}).get("properties", {}).items():
        if text := _text(head.get(key), sub):
            found.append(Target(f"header_context.{key}", key, text))
    for i, row in enumerate(data.get("extracted_records") or []):
        for key, sub in props["extracted_records"]["items"]["properties"].items():
            if key != "field_flags" and isinstance(row, dict) and (text := _text(row.get(key), sub)):
                found.append(Target(f"extracted_records[{i}].{key}", key, text, i))
    return found


def _plain(text: str) -> str:
    return re.sub(r"[\W_]+", "", text.lower())


def _written(text: str) -> list[str]:
    """How a value may stand on paper: 2026-12-05 as 5/12/2026, 05-12-26 or 5 Desember 2026; 58.0 as 58."""
    if m := re.fullmatch(r"(\d{4})-(\d\d)-(\d\d)", text):
        y, mo, d = m[1], int(m[2]), int(m[3])
        names = [MONTHS[mo - 1], MONTHS[mo - 1][:3]] if 1 <= mo <= 12 else []
        return list(dict.fromkeys(f"{a}{b}{c}" for a in (d, m[3]) for b in (mo, m[2], *names) for c in (y, y[2:])))
    if re.fullmatch(r"\d+\.0", text):
        return [text[:-2], _plain(text)]
    # "?" stands for a character the model could not read: it counts as one that differs.
    return [p] if (p := re.sub(r"[^\w?]+|_", "", text.lower())) else []


def _similar(value: str, piece: str) -> tuple[float, tuple[float, float]]:
    """Likeness of a value to (a part of) a piece of writing, and where in the piece that part is."""
    written = _plain(piece)
    if not value or not written:
        return 0.0, (0, 1)
    if len(value) <= SHORT:  # "12" is inside many longer texts: only a word of its own counts
        before = 0
        for word in map(_plain, piece.split()):
            if word == value:
                return _part(value, written, before)
            before += len(word)
        return 0.0, (0, 1)
    if (at := written.find(value)) >= 0:
        return _part(value, written, at)
    blocks = [b for b in SequenceMatcher(None, value, written, autojunk=False).get_matching_blocks() if b.size > 1]
    if not blocks:
        return 0.0, (0, 1)
    # Compared with the stretch of writing it lines up with, so a label in front does not count against it.
    start = max(0, blocks[0].b - blocks[0].a)
    end = min(len(written), blocks[-1].b + len(value) - blocks[-1].a)
    ratio = SequenceMatcher(None, value, written[start:end], autojunk=False).ratio()
    return ratio * _part(value, written, 0)[0], (start / len(written), end / len(written))


def _part(value: str, written: str, at: int) -> tuple[float, tuple[float, float]]:
    """A piece that is nothing but the value scores slightly higher than one that also says other things."""
    return 1 - 0.1 * (1 - min(1, len(value) / len(written))), (at / len(written), (at + len(value)) / len(written))


def _labelled(field: str, piece: str, start: float) -> bool:
    """The name of the field stands before the value: "Status: Normal"."""
    written = _plain(piece)
    return any(len(w) > 3 and w in written[:round(start * len(written))] for w in field.split("_"))


def _lines(found: list[Piece]) -> list[list[int]]:
    """Pieces grouped into lines of writing, top to bottom, on a photo that may be a little tilted."""
    height = median(p.box[3] - p.box[1] for p in found)

    def split(slope: float) -> tuple[float, list[list[int]]]:
        level = sorted((p.middle[1] - slope * p.middle[0], i) for i, p in enumerate(found))
        groups, spread = [[level[0][1]]], 0.0
        for (y0, _), (y, i) in zip(level, level[1:]):
            if y - y0 > height * 0.45:
                groups.append([i])
            else:
                groups[-1].append(i)
                spread += y - y0
        return len(groups) + spread / height * 0.1, groups  # fewest and flattest lines

    slopes = sorted((s / 200 for s in range(-16, 17)), key=abs)  # up to about 5 degrees, level first
    return min((split(s) for s in slopes), key=lambda x: x[0])[1]


def _rows(count: int, lines: int, worth: Callable[[int, int, int], float]) -> list[tuple[int, int] | None]:
    """The lines of each record. Records keep their order on the page and do not share lines."""
    best = [[0.0] * (lines + 1) for _ in range(count + 1)]
    choice: list[list[tuple[int, int] | None]] = [[None] * (lines + 1) for _ in range(count + 1)]
    for r in range(1, count + 1):
        for end in range(lines + 1):
            best[r][end] = best[r - 1][end]  # this record was not found
            if end and best[r][end - 1] > best[r][end]:
                best[r][end], choice[r][end] = best[r][end - 1], (-1, -1)
            for start in range(max(0, end - ROW_LINES), end):
                # Of equal choices, the fewest lines.
                value = best[r - 1][start] + worth(r - 1, start, end) - 0.001 * (end - start - 1)
                if value > best[r][end] + 1e-9:
                    best[r][end], choice[r][end] = value, (start, end)
    out: list[tuple[int, int] | None] = [None] * count
    r, end = count, lines
    while r:
        c = choice[r][end]
        if c == (-1, -1):
            end -= 1
            continue
        if c:
            out[r - 1], end = c, c[0]
        r -= 1
    return out


def _assign(options: dict[str, list[Match]], taken: set[int]) -> dict[str, Match]:
    """Best pairs first. A piece holding several values ("TD 120/80 BB 58 kg") may serve each of them once."""
    chosen: dict[str, Match] = {}
    used: dict[int, list[tuple[float, float]]] = {}
    pairs = sorted(((m, path) for path, ms in options.items() for m in ms), key=lambda x: -x[0].score)
    for m, path in pairs:
        if path in chosen or m.piece in taken:
            continue
        if any(min(m.span[1], e) - max(m.span[0], b) > 0.02 for b, e in used.get(m.piece, [])):
            continue
        chosen[path] = m
        used.setdefault(m.piece, []).append(m.span)
    taken.update(used)
    return chosen


def _cut(piece: Piece, span: tuple[float, float]) -> Box:
    x1, y1, x2, y2 = piece.box
    if span[1] - span[0] > 0.8:
        return piece.box
    width = x2 - x1
    spare = 0.03 * width  # letters are not equally wide
    return max(x1, x1 + span[0] * width - spare), y1, min(x2, x1 + span[1] * width + spare), y2


def locate(asked: list[Target], found: list[Piece]) -> dict[str, list[float]]:
    """Box per path, only for the fields whose writing was found."""
    if not asked or not found:
        return {}
    options: dict[str, list[Match]] = {}
    for t in asked:
        for i, p in enumerate(found):
            score, span = max((_similar(v, p.text) for v in _written(t.text)), default=(0.0, (0, 1)))
            if score >= GOOD:
                score += 0.1 if _labelled(t.field, p.text, span[0]) else 0
                options.setdefault(t.path, []).append(Match(score, i, span))

    lines = _lines(found)
    line_of = {i: n for n, line in enumerate(lines) for i in line}
    records = sorted({t.row for t in asked if t.row is not None})
    fields = {r: [t for t in asked if t.row == r] for r in records}
    by_line: dict[str, dict[int, float]] = {}
    for path, ms in options.items():
        for m in ms:
            n = line_of[m.piece]
            by_line.setdefault(path, {})[n] = max(m.score, by_line.get(path, {}).get(n, 0))

    def worth(r: int, start: int, end: int) -> float:
        return sum(max((s for n, s in by_line.get(t.path, {}).items() if start <= n < end), default=0.0)
                   for t in fields[records[r]])

    taken: set[int] = set()
    chosen: dict[str, Match] = {}
    places = _rows(len(records), len(lines), worth)
    for r, place in zip(records, places):
        if place:
            here = {t.path: [m for m in options.get(t.path, []) if place[0] <= line_of[m.piece] < place[1]]
                    for t in fields[r]}
            chosen |= _assign(here, taken)
    chosen |= _assign({t.path: options.get(t.path, []) for t in asked if t.row is None}, taken)
    return {p: [round(c, 4) for c in _cut(found[m.piece], m.span)] for p, m in chosen.items()}
