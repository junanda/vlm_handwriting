#!/usr/bin/env bash
# One fresh mlx-vlm server per model: collect token logprobs and the server's peak memory.
# Usage: scripts/run_confidence.sh [out_dir] [extra args for eval_confidence.py run, e.g. --limit 2]
set -uo pipefail
cd "$(dirname "$0")/.."
OUT="${1:-runs/conf-$(date +%Y%m%d-%H%M%S)}"; shift || true
mkdir -p "$OUT"
model_of() {
  case "$1" in
    glm-ocr) echo mlx-community/GLM-OCR-8bit ;;
    qwen3vl-4b) echo mlx-community/Qwen3-VL-4B-Instruct-4bit ;;
    qwen25vl-7b) echo mlx-community/Qwen2.5-VL-7B-Instruct-4bit ;;
  esac
}
echo "{" > "$OUT/memory.tmp"
for key in glm-ocr qwen3vl-4b qwen25vl-7b; do
  VLM_MODEL="$(model_of "$key")" ./scripts/run_mac_server.sh > "$OUT/server-$key.log" 2>&1 &
  until curl -s -o /dev/null http://127.0.0.1:8000/v1/models; do sleep 1; done
  PID=$(pgrep -f "mlx_vlm.server" | tail -1)
  # memory footprint (unified memory incl. Metal buffers) as reported by top, sampled every 2 s
  ( while kill -0 "$PID" 2>/dev/null; do top -l 1 -pid "$PID" -stats mem | tail -1; sleep 2; done ) > "$OUT/mem-$key.txt" &
  SAMPLER=$!
  uv run python scripts/eval_confidence.py run --model "$key" --out "$OUT" "$@"
  kill "$SAMPLER" 2>/dev/null
  pkill -f "mlx_vlm.server"; sleep 3
  PEAK=$(uv run python -c "
import re,sys
v=[]
for s in open('$OUT/mem-$key.txt'):
    m=re.match(r'\s*([\d.]+)([KMG])',s)
    if m: v.append(float(m.group(1))*{'K':1/1024,'M':1,'G':1024}[m.group(2)])
print(round(max(v)) if v else 0)")
  echo "  \"$key\": {\"peak_mb\": $PEAK}," >> "$OUT/memory.tmp"
  echo "[$key] selesai, memori puncak ${PEAK} MB"
done
sed '$ s/,$//' "$OUT/memory.tmp" > "$OUT/memory.json"; echo "}" >> "$OUT/memory.json"; rm "$OUT/memory.tmp"
uv run python scripts/eval_confidence.py analyze --out "$OUT"
