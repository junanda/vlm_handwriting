"""What the pipeline needs from a model: PageReader, and the result of one call."""

import math
from dataclasses import dataclass, field
from typing import Protocol


@dataclass
class CallResult:
    content: str
    data: dict | None
    finish_reason: str | None
    latency_s: float
    prompt_tokens: int | None
    completion_tokens: int | None
    token_logprobs: list[tuple[str, float]] = field(default_factory=list)
    error: str | None = None
    transient: bool = False  # runtime down/overloaded: worth retrying later, not a property of the page

    @property
    def mean_token_prob(self) -> float | None:
        if not self.token_logprobs:
            return None
        return math.exp(sum(lp for _, lp in self.token_logprobs) / len(self.token_logprobs))

    @property
    def min_token_prob(self) -> float | None:
        if not self.token_logprobs:
            return None
        return math.exp(min(lp for _, lp in self.token_logprobs))


class PageReader(Protocol):
    """Reads one page. adapters.vlm.VLMClient does it over an OpenAI-compatible API; tests use a fake."""

    def extract_vlm(self, image_path: str, profile: dict, model: str | None = None,
                    max_side: int | None = None) -> CallResult: ...

    def ocr_text(self, image_path: str, model: str, max_side: int | None = None,
                 prompt: str = ...) -> CallResult: ...

    def map_text(self, ocr_text: str, profile: dict, model: str) -> CallResult: ...

    def find_writing(self, image_path: str) -> CallResult: ...
