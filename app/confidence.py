"""Word confidence from token log-probabilities (Fase 0, scripts/eval_confidence.py).

A word's confidence is the lowest probability among its tokens: one unsure token is enough to make
the word doubtful. On the Kaggle sample, flagging GLM-OCR words under 0.7, or words a second model
read differently, caught 85% of its misreadings.
"""

import math
import re

_TAG = re.compile(r"<[^>]+>")
_WORD = re.compile(r"[^\W_]+", re.UNICODE)


def word_confidences(content: str, tokens: list) -> list[tuple[str, float]]:
    """Map token probabilities onto the words of the output text."""
    text = "".join(t for t, _ in tokens)
    if text != content:  # tokens should reproduce the text; if not, align by searching forward
        spans, pos = [], 0
        for t, lp in tokens:
            i = content.find(t, pos) if t else -1
            if i < 0:
                spans.append((pos, pos, lp))
            else:
                spans.append((i, i + len(t), lp))
                pos = i + len(t)
    else:
        spans, pos = [], 0
        for t, lp in tokens:
            spans.append((pos, pos + len(t), lp))
            pos += len(t)
    masked = _TAG.sub(lambda m: " " * len(m.group()), content)  # ignore HTML/markup words
    words, j = [], 0
    for m in _WORD.finditer(masked):
        a, b = m.span()
        while j < len(spans) and spans[j][1] <= a:
            j += 1
        k, lps = j, []
        while k < len(spans) and spans[k][0] < b:
            lps.append(spans[k][2])
            k += 1
        if lps:
            words.append((m.group().lower(), math.exp(min(lps))))
    return words
