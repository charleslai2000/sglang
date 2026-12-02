#!/usr/bin/env bash
# Bounded A/reference capture for selected token-ID prompts. Run as one locked workload.
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-hicache
VENV=/home/ubuntu/venvs/sglang-3090
MODEL=/data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf
RUN=/data/sglang-hicache/gemma4-12b/runs/t0211
OUT=${T0211_OUT:-$RUN/reference}
LLAMA=/home/ubuntu/workspaces/3rdparty/llama.cpp-t021/build/bin/llama-server
PORT=32121
mkdir -p "$OUT"
exec 9>/tmp/f1-r16b-gpu-exclusive.lock
flock -n 9 || { echo 'GPU lock busy' >&2; exit 3; }
{
 echo "start=$(date -Is)"; echo "head=$(git -C "$ROOT" rev-parse HEAD)"; echo "tag=$(git -C "$ROOT" describe --tags --exact-match 2>/dev/null || echo none)"
 echo "model_sha256=$(sha256sum "$MODEL" | awk '{print $1}')"; echo "llama_version=$("$LLAMA" --version 2>&1 | head -1)"; echo "port=$PORT kv=bf16/bf16 batch=1 graphs=off"
 echo "input_ids=$RUN/fixed-inputs.json"
} > "$OUT/manifest.txt"
"$LLAMA" -m "$MODEL" -c 8192 -np 1 -ngl 99 -ctk bf16 -ctv bf16 --no-warmup --host 127.0.0.1 --port "$PORT" >"$OUT/server.log" 2>&1 &
SP=$!
cleanup(){ kill -TERM "$SP" 2>/dev/null || true; for _ in $(seq 1 30); do kill -0 "$SP" 2>/dev/null || break; sleep 1; done; kill -KILL "$SP" 2>/dev/null || true; wait "$SP" 2>/dev/null || true; }
trap cleanup EXIT
for i in $(seq 1 180); do if curl -sf http://127.0.0.1:$PORT/health >/dev/null; then break; fi; sleep 2; done
curl -sf http://127.0.0.1:$PORT/health >/dev/null || { echo 'llama health timeout'; exit 4; }
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 PYTHONNOUSERSITE=1 "$VENV/bin/python" "$ROOT/control/gemma4-12b-numerical-debug/runs/capture_reference.py" --port "$PORT" --out "$OUT/logits.json"
printf 'exit=%s\n' "$?" > "$OUT/exit.txt"
