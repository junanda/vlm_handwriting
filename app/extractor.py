"""Client for any OpenAI-compatible local VLM runtime (mlx-vlm, vLLM, llama.cpp, Ollama).

Three extraction modes:
  - vlm:       one VLM call, image -> schema JSON (Pola 1, main path)
  - ocr:       OCR-only call, image -> plain text (stage 1 of Pola 2)
  - text_map:  text-only LLM call, OCR text -> schema JSON (stage 2 of Pola 2)
  - glm_ie:    GLM-OCR "information extraction" prompt with a JSON template
"""

import base64
import io
import json
import math
import time
from dataclasses import dataclass, field

from openai import APIConnectionError, APITimeoutError, InternalServerError, OpenAI, RateLimitError
from PIL import Image, ImageOps
from pillow_heif import register_heif_opener

from .config import Settings, get_settings

register_heif_opener()  # iPad/iPhone cameras save HEIC by default


class ExtractionError(Exception):
    pass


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


def prepare_image(image_path: str, max_side: int) -> tuple[str, tuple[int, int]]:
    """Fix EXIF rotation, cap the longest side (controls image token count), re-encode as JPEG."""
    img = ImageOps.exif_transpose(Image.open(image_path)).convert("RGB")
    img.thumbnail((max_side, max_side), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return base64.b64encode(buf.getvalue()).decode(), img.size


def build_system_prompt(profile: dict) -> str:
    categories = ", ".join(profile["allowed_document_types"])
    return f"""Anda adalah mesin OCR dan ekstraksi dokumen tulisan tangan berbahasa Indonesia.
Konteks proyek: {profile['project_name']}
Instruksi domain: {profile.get('domain_instructions', '')}

Tugas:
1. Klasifikasikan halaman ke salah satu kategori: [{categories}]. Jika tidak cocok, pilih "lainnya".
2. Baca seluruh teks cetak dan tulisan tangan dengan teliti, baris demi baris.
3. Isi JSON sesuai skema. Satu baris tabel/poin = satu item di extracted_records, urut sesuai halaman.

Aturan:
- Tulis ulang teks persis seperti di dokumen. Jangan meringkas, menerjemahkan, atau mengarang.
- Kolom yang kosong atau hanya berisi tanda '-' -> null.
- Tanggal -> YYYY-MM-DD. Tanggal ditulis hari/bulan/tahun: 6/12/2026 = 2026-12-06. Jam -> HH:MM.
- Jika ada karakter yang tidak terbaca pasti, ganti karakter itu dengan '?' dan tambahkan nama kolomnya ke field_flags pada record tersebut.
- Output HANYA JSON."""


def schema_template(schema: dict):
    """Turn a JSON Schema into an empty example object (GLM-OCR IE prompt format)."""
    t = schema.get("type")
    types = t if isinstance(t, list) else [t]
    if "object" in types:
        return {k: schema_template(v) for k, v in schema.get("properties", {}).items() if k != "field_flags"}
    if "array" in types:
        item = schema.get("items", {})
        return [schema_template(item)] if item.get("type") == "object" else []
    if schema.get("enum"):
        return "|".join(schema["enum"])
    return ""


def parse_json(text: str) -> dict:
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else text[3:]
        text = text.rsplit("```", 1)[0]
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise json.JSONDecodeError("no JSON object found", text, 0)
    return json.loads(text[start : end + 1])


def looks_like_loop(text: str, tail: int = 800, min_repeats: int = 4, min_span: int = 120) -> bool:
    """True when the output ends in the same chunk repeated over and over (repetition loop, seen on
    dense pages with all three Fase 0 models). Dot/dash leaders are ignored: the unit must hold text."""
    t = text[-tail:]
    for size in range(4, len(t) // min_repeats + 1):
        unit = t[-size:]
        if sum(ch.isalnum() for ch in unit) < 2:
            continue
        reps, end = 1, len(t) - size
        while end - size >= 0 and t[end - size:end] == unit:
            reps, end = reps + 1, end - size
        if reps >= min_repeats and reps * size >= min_span:
            return True
    return False


class VLMClient:
    def __init__(self, settings: Settings | None = None):
        self.s = settings or get_settings()
        self.client = OpenAI(base_url=self.s.vlm_base_url, api_key=self.s.vlm_api_key, timeout=self.s.vlm_timeout_s)

    def _chat(self, messages: list, model: str, schema: dict | None, expect_json: bool) -> CallResult:
        kwargs: dict = dict(model=model, temperature=0.0, max_tokens=self.s.vlm_max_tokens, messages=messages)
        if schema is not None and self.s.vlm_json_schema:
            kwargs["response_format"] = {"type": "json_schema", "json_schema": {"name": "extraction", "schema": schema}}
        if self.s.vlm_logprobs:
            kwargs["logprobs"] = True
        t0 = time.perf_counter()
        try:
            resp = self.client.chat.completions.create(**kwargs)
        except Exception as e:  # network / runtime error: report, don't crash a batch
            transient = isinstance(e, (APIConnectionError, APITimeoutError, InternalServerError, RateLimitError))
            return CallResult("", None, None, time.perf_counter() - t0, None, None,
                              error=f"{type(e).__name__}: {e}", transient=transient)
        latency = time.perf_counter() - t0
        choice = resp.choices[0]
        content = choice.message.content or ""
        lps = []
        if getattr(choice, "logprobs", None) and choice.logprobs.content:
            lps = [(t.token, t.logprob) for t in choice.logprobs.content if t.logprob is not None]
        usage = resp.usage
        result = CallResult(
            content=content,
            data=None,
            finish_reason=choice.finish_reason,
            latency_s=latency,
            prompt_tokens=getattr(usage, "prompt_tokens", None),
            completion_tokens=getattr(usage, "completion_tokens", None),
            token_logprobs=lps,
        )
        # Only judged on truncated output: blank table rows legitimately repeat in a finished answer.
        if choice.finish_reason == "length":
            result.error = ("output berulang (repetition loop): halaman perlu dicek manual atau difoto ulang"
                            if looks_like_loop(content) else
                            "output truncated (finish_reason=length): raise VLM_MAX_TOKENS / max-model-len")
        if expect_json:
            try:
                result.data = parse_json(content)
            except json.JSONDecodeError as e:
                result.error = result.error or f"invalid JSON: {e}"
        return result

    @staticmethod
    def _image_part(b64: str) -> dict:
        return {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}}

    def extract_vlm(self, image_path: str, profile: dict, model: str | None = None, max_side: int | None = None) -> CallResult:
        """Pola 1: one call, image -> schema JSON."""
        b64, _ = prepare_image(image_path, max_side or self.s.img_max_side)
        schema = profile["output_schema"]
        messages = [
            {"role": "system", "content": build_system_prompt(profile)},
            {"role": "user", "content": [
                self._image_part(b64),
                {"type": "text", "text": "Klasifikasikan dan ekstrak dokumen ini sesuai skema JSON berikut:\n"
                 + json.dumps(schema, ensure_ascii=False)},
            ]},
        ]
        return self._chat(messages, model or self.s.vlm_model, schema, expect_json=True)

    def ocr_text(self, image_path: str, model: str, max_side: int | None = None,
                 prompt: str = "Text Recognition:") -> CallResult:
        """Pola 2 stage 1: plain OCR. The default prompt is GLM-OCR's; general VLMs get a transcription prompt."""
        b64, _ = prepare_image(image_path, max_side or self.s.img_max_side)
        messages = [{"role": "user", "content": [self._image_part(b64), {"type": "text", "text": prompt}]}]
        return self._chat(messages, model, None, expect_json=False)

    def map_text(self, ocr_text: str, profile: dict, model: str) -> CallResult:
        """Pola 2 stage 2: OCR text -> schema JSON with a text-only LLM call."""
        schema = profile["output_schema"]
        messages = [
            {"role": "system", "content": build_system_prompt(profile)},
            {"role": "user", "content": "Berikut hasil OCR mentah dari satu halaman dokumen tulisan tangan. "
             "Petakan ke skema JSON. Pertahankan ejaan sesuai hasil OCR.\n\n--- OCR ---\n"
             + ocr_text + "\n--- akhir OCR ---\n\nSkema:\n" + json.dumps(schema, ensure_ascii=False)},
        ]
        return self._chat(messages, model, schema, expect_json=True)

    def extract_glm_ie(self, image_path: str, profile: dict, model: str, max_side: int | None = None) -> CallResult:
        """GLM-OCR information-extraction prompt: fixed template, model fills values."""
        b64, _ = prepare_image(image_path, max_side or self.s.img_max_side)
        template = json.dumps(schema_template(profile["output_schema"]), ensure_ascii=False, indent=2)
        prompt = "请按下列JSON格式输出图中信息:\n" + template
        messages = [{"role": "user", "content": [self._image_part(b64), {"type": "text", "text": prompt}]}]
        return self._chat(messages, model, None, expect_json=True)
