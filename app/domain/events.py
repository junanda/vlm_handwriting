"""Processing events: what happened to a page and how long it took, never what the page says."""

from collections.abc import Callable

INFO, WARNING, ERROR = "info", "warning", "error"
LEVELS = (INFO, WARNING, ERROR)
STAGES = ("received", "queued", "started", "ocr", "map", "read", "compare", "validate", "retry", "done", "locate",
          "failed")

# note(stage, duration_s=None, level=INFO, message="")
Note = Callable[..., None]


def no_note(stage: str, duration_s: float | None = None, level: str = INFO, message: str = "") -> None:
    pass


def kind_of(error: str | None) -> str:
    """'InternalServerError: ...body...' -> 'InternalServerError'. The rest of a runtime error may quote the page."""
    return (error or "").split(":")[0][:120]
