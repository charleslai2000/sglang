#!/usr/bin/env bash
# Bounded exact-ID, one-token diagnostics. Holds the designated lock and reaps server.
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-1.0
VENV=/home/ubuntu/venvs/sglang-v1.0-m02
MODEL=/data/sglang-hicache/gemma4-12b/model
GGUF=$MODEL/gemma-4-12b-it-qat-q4_0.gguf
LIB=/home/ubuntu/workspaces/3rdparty/.s3-build/sgl-kernel-v1m02-sm86-gguf/sm86/common_ops.so
OUT="$ROOT/control/sglang-1.0-gemma4-12b-l1-migration/runs/one-token-$(date -u +%Y%m%dT%H%M%SZ)"
PORT=${PORT:-30226}
LOCK=/tmp/f1-r16b-gpu-exclusive.lock
mkdir -p "$OUT/runtime-tensors" "$OUT/logits"
exec 9>"$LOCK"
flock -n 9 || { echo "GPU lock busy: $LOCK" >&2; exit 75; }
cd "$ROOT"
export PYTHONPATH="$ROOT/python/sglang/kernels/aot/python:$ROOT/python"
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
export LD_LIBRARY_PATH="/home/ubuntu/venvs/sglang-v1.0-m02/lib/python3.12/site-packages/nvidia/cu13/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export SGLANG_KERNEL_COMMON_OPS_PATH="$LIB"
export SGLANG_GEMMA4_SWA_POOL_TOKENS=40960
export SGLANG_GGUF_HUMMING=0 SGLANG_FA2_RAGGED_EXTEND=0
export SGLANG_GGUF_RUNTIME_PROBE_DIR="$OUT/runtime-tensors"
export SGLANG_T0212_LOGITS_DUMP_DIR="$OUT/logits"
printf 'start=%s\nhost=%s\nport=%s\nlock=%s\nlibrary=%s\nlibrary_sha256=%s\ncommand=python -m sglang.launch_server --model-path %s --port %s --disable-decode-cuda-graph --disable-prefill-cuda-graph --disable-radix-cache\n' "$(date -Is)" "$(hostname)" "$PORT" "$LOCK" "$LIB" "$(sha256sum "$LIB" | cut -d' ' -f1)" "$GGUF" "$PORT" > "$OUT/intent.txt"
timeout --signal=TERM --kill-after=30s 1800s "$VENV/bin/python" -m sglang.launch_server \
  --model-path "$GGUF" --tokenizer-path "$MODEL" --served-model-name gemma4-12b \
  --host 127.0.0.1 --port "$PORT" --tp-size 1 --device cuda \
  --kv-cache-dtype fp8_e5m2 --attention-backend triton --mem-fraction-static 0.96 \
  --max-total-tokens 1146880 --context-length 32768 --max-running-requests 1 \
  --swa-full-tokens-ratio 0.8 --chunked-prefill-size 2048 \
  --disable-decode-cuda-graph --disable-prefill-cuda-graph --disable-radix-cache \
  --trust-remote-code --load-format gguf \
  --skip-server-warmup >"$OUT/server.log" 2>&1 &
server_pid=$!
cleanup() { kill -TERM -- -"$server_pid" 2>/dev/null || kill -TERM "$server_pid" 2>/dev/null; wait "$server_pid" 2>/dev/null || true; }
trap cleanup EXIT INT TERM
ready=0
for i in $(seq 1 600); do
  if curl -fsS "http://127.0.0.1:$PORT/health_generate" >"$OUT/health.json" 2>/dev/null; then ready=1; break; fi
  kill -0 "$server_pid" 2>/dev/null || break
  sleep 1
done
if (( ! ready )); then echo 'server not ready' >&2; exit 124; fi
curl -fsS "http://127.0.0.1:$PORT/generate" -H 'Content-Type: application/json' \
  -d '{"input_ids":[818,5279,529,7001,563],"sampling_params":{"max_new_tokens":1,"temperature":0},"return_logprob":true,"logprob_start_len":0,"return_token_ids":true}' \
  > "$OUT/completion.json"
printf 'client_rc=0\nend=%s\n' "$(date -Is)" >> "$OUT/intent.txt"
echo "$OUT"
