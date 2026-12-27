#!/usr/bin/env bash
# OpenAI-compatible VLM server on Apple Silicon (mlx-vlm >= 0.8.6, verified 2026-12-27).
# Serves both /v1/chat/completions and /chat/completions, supports response_format json_schema
# (llguidance) and logprobs. The model is loaded on the first request that names it, so the
# benchmark can switch models through the request's "model" field.
set -euo pipefail
cd "$(dirname "$0")/.."

HOST="${VLM_HOST:-127.0.0.1}"
PORT="${VLM_PORT:-8000}"
MODEL="${VLM_MODEL:-mlx-community/Qwen3-VL-4B-Instruct-4bit}"

# Never reach out to huggingface.co at runtime (models must already be in the local cache).
export HF_HUB_OFFLINE="${HF_HUB_OFFLINE:-1}"

exec uv run python -m mlx_vlm.server \
  --host "$HOST" --port "$PORT" \
  --model "$MODEL" \
  --max-tokens "${VLM_MAX_TOKENS:-4096}"
