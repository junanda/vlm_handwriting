"""The spot check: about REVIEW_SAMPLE_PCT of green pages also go to a reviewer.

A page is picked when the first byte of md5(page_id) is below the threshold, so the choice is stable.
"""

import hashlib


def sample_below(pct: float) -> int:
    return round(pct * 256 / 100)


def is_sampled(page_id: str, below: int) -> bool:
    """The rule of sample_sql() in adapters/db/pages.py, for one page."""
    return hashlib.md5(page_id.encode()).digest()[0] < below
