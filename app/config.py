"""Runtime settings, read from environment variables.

The same code runs against mlx-vlm (macOS), vLLM or llama.cpp/Ollama (Ubuntu):
only these variables change between environments.
"""

import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent


def _bool(name: str, default: str) -> bool:
    return os.getenv(name, default).strip().lower() in ("1", "true", "yes", "on")


def _days(value: str) -> float | None:
    return None if value.strip().lower() in ("", "off", "none", "never") else float(value)


@dataclass(frozen=True)
class Settings:
    vlm_base_url: str = field(default_factory=lambda: os.getenv("VLM_BASE_URL", "http://127.0.0.1:8000/v1"))
    vlm_api_key: str = field(default_factory=lambda: os.getenv("VLM_API_KEY", "local"))
    # Alias served by the runtime (vLLM --served-model-name) or a model path (mlx-vlm loads it on demand).
    vlm_model: str = field(default_factory=lambda: os.getenv("VLM_MODEL", "mlx-community/Qwen3-VL-4B-Instruct-4bit"))
    vlm_max_tokens: int = field(default_factory=lambda: int(os.getenv("VLM_MAX_TOKENS", "4096")))
    vlm_timeout_s: float = field(default_factory=lambda: float(os.getenv("VLM_TIMEOUT_S", "600")))
    # Runtime supports response_format={"type": "json_schema"} (mlx-vlm >= 0.8, vLLM, llama.cpp, Ollama).
    vlm_json_schema: bool = field(default_factory=lambda: _bool("VLM_JSON_SCHEMA", "1"))
    vlm_logprobs: bool = field(default_factory=lambda: _bool("VLM_LOGPROBS", "1"))
    img_max_side: int = field(default_factory=lambda: int(os.getenv("IMG_MAX_SIDE", "1600")))
    # "pola1": one VLM call, image -> schema. "pola2": an OCR model reads the page, VLM_MODEL maps the
    # text to the schema. A profile can choose with "pipeline".
    pipeline_mode: str = field(default_factory=lambda: os.getenv("PIPELINE_MODE", "pola1"))
    # Pola 2 OCR stage. A separate server in production (two vLLM processes); the same mlx-vlm server on a Mac.
    ocr_base_url: str = field(default_factory=lambda: os.getenv("OCR_BASE_URL") or os.getenv("VLM_BASE_URL", "http://127.0.0.1:8000/v1"))
    ocr_model: str = field(default_factory=lambda: os.getenv("OCR_MODEL", "mlx-community/GLM-OCR-8bit"))
    ocr_max_side: int = field(default_factory=lambda: int(os.getenv("OCR_MAX_SIDE", "1280")))
    ocr_prompt: str = field(default_factory=lambda: os.getenv("OCR_PROMPT", "Text Recognition:"))
    # OCR words below this confidence mark the fields that contain them as doubtful (Fase 0: 0.7).
    ocr_word_conf: float = field(default_factory=lambda: float(os.getenv("OCR_WORD_CONF", "0.7")))
    # Place of each field on the photo, asked in one more VLM call: right after a yellow or red
    # page, and for all other pages when the queue is empty.
    # The VLM must be able to answer with coordinates (Qwen3-VL can).
    locate_fields: bool = field(default_factory=lambda: _bool("LOCATE_FIELDS", "1"))
    # About 40 tokens per piece of writing. Also what ends a repetition loop.
    locate_max_tokens: int = field(default_factory=lambda: int(os.getenv("LOCATE_MAX_TOKENS", "4096")))
    locate_timeout_s: float = field(default_factory=lambda: float(os.getenv("LOCATE_TIMEOUT_S", "180")))
    # More servers an admin may choose in the dashboard, comma separated. The two above are always on the list.
    model_servers: tuple[str, ...] = field(default_factory=lambda: tuple(
        u.strip() for u in os.getenv("MODEL_SERVERS", "").split(",") if u.strip()))
    schemas_dir: Path = field(default_factory=lambda: Path(os.getenv("SCHEMAS_DIR", ROOT / "schemas")))

    # Upload, queue and worker (brief D.4a). Defaults match docker-compose.yml for development.
    amqp_url: str = field(default_factory=lambda: os.getenv("AMQP_URL", "amqp://ocr:ocr@127.0.0.1:5673/"))
    database_url: str = field(default_factory=lambda: os.getenv("DATABASE_URL", "postgresql://ocr:ocr@127.0.0.1:5433/ocr"))
    queue_name: str = field(default_factory=lambda: os.getenv("QUEUE_NAME", "ocr.pages"))
    # Delayed retries go through one TTL queue per step; the page waits in the first step >= its delay.
    retry_steps_s: tuple[int, ...] = field(default_factory=lambda: tuple(
        int(x) for x in os.getenv("RETRY_STEPS_S", "30,60,120,300,600").split(",")))
    upload_dir: Path = field(default_factory=lambda: Path(os.getenv("UPLOAD_DIR", ROOT / "uploads/pages")))
    # Unfinished resumable uploads older than this are deleted.
    tus_expire_h: float = field(default_factory=lambda: float(os.getenv("TUS_EXPIRE_H", "72")))
    max_upload_mb: float = field(default_factory=lambda: float(os.getenv("MAX_UPLOAD_MB", "25")))
    # Empty disables auth, for local development only.
    api_token: str = field(default_factory=lambda: os.getenv("API_TOKEN", ""))
    # Pages processed at once (RabbitMQ prefetch). GPU with vLLM: 2-4. CPU or Mac: 1.
    worker_max_jobs: int = field(default_factory=lambda: int(os.getenv("WORKER_MAX_JOBS", "1")))
    # Limit for one page, all model calls included. A page past it goes to manual review.
    page_timeout_s: float = field(default_factory=lambda: float(os.getenv("PAGE_TIMEOUT_S", "900")))
    # Tries for errors caused by the page itself (unreadable file, bug).
    max_tries: int = field(default_factory=lambda: int(os.getenv("JOB_MAX_TRIES", "3")))
    # How long to keep retrying while the inference server is unreachable before failing the page.
    runtime_wait_h: float = field(default_factory=lambda: float(os.getenv("RUNTIME_WAIT_H", "24")))
    # "HH:MM-HH:MM", may cross midnight ("19:00-06:00"). The worker only consumes inside it;
    # uploads are accepted at any time. Empty means process on arrival.
    schedule_window: str = field(default_factory=lambda: os.getenv("SCHEDULE_WINDOW", ""))

    # Photos are deleted this many days after a reviewer's decision, or after a green page was accepted
    # without review. "off" keeps photos. A profile can set its own "photo_retention_days".
    photo_retention_days: float | None = field(default_factory=lambda: _days(os.getenv("PHOTO_RETENTION_DAYS", "30")))

    # Processing events (the dashboard's log) are deleted after this many days. "off" keeps them.
    events_retention_days: float | None = field(default_factory=lambda: _days(os.getenv("EVENTS_RETENTION_DAYS", "90")))

    # Server clock (app/adapters/clock.py). Offsets past this count as not synchronised; the worker checks this often.
    clock_max_offset_s: float = field(default_factory=lambda: float(os.getenv("CLOCK_MAX_OFFSET_S", "1.0")))
    clock_check_s: float = field(default_factory=lambda: float(os.getenv("CLOCK_CHECK_S", "600")))

    # Review UI (web/review). A session cookie lasts this long.
    review_session_h: float = field(default_factory=lambda: float(os.getenv("REVIEW_SESSION_H", "12")))
    # Share of green pages also put in the review queue as a spot check (brief: 5%).
    review_sample_pct: float = field(default_factory=lambda: float(os.getenv("REVIEW_SAMPLE_PCT", "5")))
    # "auto": Secure cookie when the request came over HTTPS (X-Forwarded-Proto from the proxy counts).
    cookie_secure: str = field(default_factory=lambda: os.getenv("COOKIE_SECURE", "auto"))

    @property
    def trial_dir(self) -> Path:
        """Photos sent only to try a document type on; removed by the retention job."""
        return self.upload_dir / ".uji"


# Settings the dashboard may show. Everything else (tokens, passwords, DSNs) stays on the server.
MODEL_SETTINGS = {
    "pipeline_mode": "PIPELINE_MODE", "vlm_base_url": "VLM_BASE_URL", "vlm_model": "VLM_MODEL",
    "vlm_max_tokens": "VLM_MAX_TOKENS", "vlm_timeout_s": "VLM_TIMEOUT_S", "img_max_side": "IMG_MAX_SIDE",
    "ocr_base_url": "OCR_BASE_URL", "ocr_model": "OCR_MODEL", "ocr_max_side": "OCR_MAX_SIDE",
    "ocr_word_conf": "OCR_WORD_CONF", "worker_max_jobs": "WORKER_MAX_JOBS", "page_timeout_s": "PAGE_TIMEOUT_S",
}


def safe_url(url: str) -> str:
    """Without a user name, password or query string."""
    u = urlsplit(url)
    return f"{u.scheme}://{u.netloc.rpartition('@')[2]}{u.path.rstrip('/')}"


def model_settings(s: Settings) -> dict[str, dict]:
    out = {}
    for name, env in MODEL_SETTINGS.items():
        value = getattr(s, name)
        out[name] = {"value": safe_url(value) if name.endswith("_url") else value, "env": env,
                     "source": "environment" if os.getenv(env) else "default"}
    return out


def get_settings() -> Settings:
    return Settings()
