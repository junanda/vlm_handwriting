"""Queue rules shared by the API and the worker: page priority and the scheduled-mode window."""

from datetime import datetime, time, timedelta


def priority_of(profile: dict) -> str:
    return "high" if profile.get("queue_priority") == "high" else "normal"


def parse_window(spec: str) -> tuple[time, time] | None:
    if not spec.strip():
        return None
    try:
        a, b = (time.fromisoformat(x.strip()) for x in spec.split("-"))
    except ValueError as e:
        raise ValueError(f"SCHEDULE_WINDOW must look like '19:00-06:00', got {spec!r}") from e
    return a, b


def in_window(window: tuple[time, time] | None, now: datetime) -> bool:
    if window is None:
        return True
    start, end, t = window[0], window[1], now.time()
    return start <= t < end if start <= end else (t >= start or t < end)


def next_window_start(window: tuple[time, time] | None, now: datetime) -> datetime | None:
    if window is None or in_window(window, now):
        return None
    candidate = now.replace(hour=window[0].hour, minute=window[0].minute, second=0, microsecond=0)
    return candidate if candidate > now else candidate + timedelta(days=1)


def retry_delay_s(n: int) -> float:
    """Backoff for the nth retry: 30 s, 60 s, 120 s, ... capped at 10 minutes."""
    return min(30 * 2 ** (n - 1), 600)
