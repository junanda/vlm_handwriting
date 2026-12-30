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
import time

from openai import APIConnectionError, APITimeoutError, InternalServerError, OpenAI, RateLimitError
from PIL import Image, ImageOps
from pillow_heif import register_heif_opener

from ..config import Settings, get_settings
from ..domain.reading import CallResult

register_heif_opener()  # iPad/iPhone cameras save HEIC by default


class ExtractionError(Exception):
    pass


def prepare_image(image_path: str, max_side: int) -> tuple[str, tuple[int, int]]:
    """Fix EXIF rotation, cap the longest side (controls image token count), re-encode as JPEG."""
    img = ImageOps.exif_transpose(Image.open(image_path)).convert("RGB")
    img.thumbnail((max_side, max_side), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return base64.b64encode(buf.getvalue()).decode(), img.size


WRITINGS = {"tangan": "tulisan tangan", "cetak": "cetak", "campuran": "cetak dan tulisan tangan"}


def writing_of(profile: dict) -> str:
    return WRITINGS[profile.get("writing", "tangan")]


def build_system_prompt(profile: dict) -> str:
    categories = ", ".join(profile["allowed_document_types"])
    return f"""Anda adalah mesin OCR dan ekstraksi dokumen {writing_of(profile)} berbahasa Indonesia.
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


def reading_schema(profile: dict) -> dict:
    """The form of the model's answer. It differs from the stored form for amounts of money (domain/money.py)."""
    return profile.get("reading_schema", profile["output_schema"])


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


def parse_cut_json(text: str) -> dict | None:
    """What was finished in an answer that was cut off: everything up to the last closed object. In a loop the model
    keeps adding rows, so those at the end that are empty or were there before are dropped. None when nothing was finished."""
    open_, cut, in_string, escaped = [], None, False, False
    start = text.find("{")
    for i, c in enumerate(text[start:] if start >= 0 else ""):
        if in_string:
            in_string, escaped = escaped or c != '"', c == "\\" and not escaped
        elif c == '"':
            in_string = True
        elif c in "{[":
            open_.append("}" if c == "{" else "]")
        elif c in "}]" and open_:
            open_.pop()
            if c == "}":
                cut = i + 1, "".join(reversed(open_))
    if cut is None:
        return None
    try:
        data = json.loads(text[start : start + cut[0]] + cut[1])
    except json.JSONDecodeError:
        return None
    rows = data.get("extracted_records")
    if isinstance(rows, list):
        def blank(row) -> bool:
            return isinstance(row, dict) and all(v in (None, "") for k, v in row.items() if k != "field_flags")
        while rows and (blank(rows[-1]) or rows[-1] in rows[:-1]):
            rows.pop()
    return data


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

    def _chat(self, messages: list, model: str, schema: dict | None, expect_json: bool,
              max_tokens: int | None = None, retries: int | None = None) -> CallResult:
        kwargs: dict = dict(model=model, temperature=0.0, messages=messages,
                            max_tokens=max_tokens or self.s.vlm_max_tokens)
        if schema is not None and self.s.vlm_json_schema:
            kwargs["response_format"] = {"type": "json_schema", "json_schema": {"name": "extraction", "schema": schema}}
        if self.s.vlm_logprobs:
            kwargs["logprobs"] = True
        t0 = time.perf_counter()
        try:
            client = self.client if retries is None else self.client.with_options(max_retries=retries)
            resp = client.chat.completions.create(**kwargs)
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
                if choice.finish_reason == "length":
                    result.data = parse_cut_json(content)  # the error stays, so the page is red
                result.error = result.error or f"invalid JSON: {e}"
        return result

    @staticmethod
    def _image_part(b64: str) -> dict:
        return {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}}

    def extract_vlm(self, image_path: str, profile: dict, model: str | None = None, max_side: int | None = None) -> CallResult:
        """Pola 1: one call, image -> schema JSON."""
        b64, _ = prepare_image(image_path, max_side or self.s.img_max_side)
        schema = reading_schema(profile)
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
        schema = reading_schema(profile)
        messages = [
            {"role": "system", "content": build_system_prompt(profile)},
            {"role": "user", "content": f"Berikut hasil OCR mentah dari satu halaman dokumen {writing_of(profile)}. "
             "Petakan ke skema JSON. Pertahankan ejaan sesuai hasil OCR.\n\n--- OCR ---\n"
             + ocr_text + "\n--- akhir OCR ---\n\nSkema:\n" + json.dumps(schema, ensure_ascii=False)},
        ]
        return self._chat(messages, model, schema, expect_json=True)

    def find_writing(self, image_path: str) -> CallResult:
        """Every piece of writing on the page with its box, in thousandths; domain.location.pieces reads the answer."""
        b64, _ = prepare_image(image_path, self.s.img_max_side)
        # Qwen-VL's own wording for this task.
        prompt = ("Spotting all the text in the image, and output in JSON format as "
                  "[{'bbox_2d': [x1, y1, x2, y2], 'text_content': 'text'}, ...].")
        corner = {"type": "integer", "minimum": 0, "maximum": 1000}
        schema = {"type": "array", "items": {"type": "object", "required": ["bbox_2d", "text_content"], "properties": {
            "bbox_2d": {"type": "array", "items": corner, "minItems": 4, "maxItems": 4},
            "text_content": {"type": "string"}}}}
        messages = [{"role": "user", "content": [self._image_part(b64), {"type": "text", "text": prompt}]}]
        return self._chat(messages, self.s.vlm_model, schema, expect_json=False, max_tokens=self.s.locate_max_tokens,
                          retries=0)

    def extract_glm_ie(self, image_path: str, profile: dict, model: str, max_side: int | None = None) -> CallResult:
        """GLM-OCR information-extraction prompt: fixed template, model fills values."""
        b64, _ = prepare_image(image_path, max_side or self.s.img_max_side)
        template = json.dumps(schema_template(profile["output_schema"]), ensure_ascii=False, indent=2)
        prompt = "请按下列JSON格式输出图中信息:\n" + template
        messages = [{"role": "user", "content": [self._image_part(b64), {"type": "text", "text": prompt}]}]
        return self._chat(messages, model, None, expect_json=True)
