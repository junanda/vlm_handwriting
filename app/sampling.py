"""The spot check: about REVIEW_SAMPLE_PCT of green pages also go to a reviewer.

A page is picked when the first byte of md5(page_id) is below the threshold, so the choice is stable.
"""


def sample_below(pct: float) -> int:
    return round(pct * 256 / 100)
