"""Finds where each field stands on the photo, after the page itself has been read and stored."""

from collections.abc import Callable
from dataclasses import replace

from ..adapters.schema_registry import get_profile
from ..config import Settings
from ..domain.location import locate, pieces, targets
from ..domain.reading import PageReader


class NotLocated(Exception):
    """The model gave no usable answer. The message holds no page content."""

    def __init__(self, message: str, server_down: bool = False):
        super().__init__(message)
        self.server_down = server_down  # nothing to do with this page


def locate_page(image_path: str, profile_name: str, result: dict, s: Settings, *,
                make_reader: Callable[[Settings], PageReader]) -> dict:
    asked = targets(result, get_profile(profile_name)["output_schema"])
    if not asked:
        return {"model": s.vlm_model, "asked": 0, "boxes": {}}
    answer = make_reader(replace(s, vlm_timeout_s=s.locate_timeout_s)).find_writing(image_path)
    found = pieces(answer.content or "")  # an answer that was cut off is still good up to there
    if not found:
        # A call that takes too long is the page's doing (a repetition loop), so it counts as a try.
        down = answer.transient and not (answer.error or "").startswith("APITimeoutError")
        raise NotLocated("server model gagal menjawab" if answer.error else "model tidak menemukan tulisan", down)
    return {"model": s.vlm_model, "asked": len(asked), "boxes": locate(asked, found)}
