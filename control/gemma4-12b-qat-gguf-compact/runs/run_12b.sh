#!/usr/bin/env bash
# Launch the Gemma4 12B QAT Q4_0 GGUF service under the project GPU lock.
#
#   run_12b.sh <out-dir> [extra server args...]
#
# Writes server.log, launch-argv.txt, readiness + memory snapshots into <out-dir>,
# issues one short generation request and stops the service again. The lock is
# held for the whole run so concurrent GPU work cannot interleave.
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-hicache
VENV=/home/ubuntu/venvs/sglang-3090
AOT=/data/sglang-hicache/g2-quasar-runs/20261110T-g2-postrope-e5m2-quality/aot-sm86-package
OVERLAY=$ROOT/control/gemma4-w4a16-3090-performance-capacity/runs/overlay
MODEL=/data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf
LOCK=/tmp/f1-r16b-gpu-exclusive.lock
OUT=${1:?usage: run_12b.sh <out-dir> [args...]}
shift
PORT=${PORT:-31501}

mkdir -p "$OUT"
exec 9>"$LOCK"
flock -n 9 || { echo GPU_LOCK_BUSY | tee "$OUT/preflight.txt"; exit 90; }
if ss -ltn | grep -q ":$PORT\\b"; then echo "PORT_BUSY $PORT" | tee "$OUT/preflight.txt"; exit 91; fi
printf 'lock=acquired port=%s gpu_free=%s\n' "$PORT" "$(nvidia-smi --query-gpu=memory.used --format=csv,noheader)" > "$OUT/preflight.txt"

export PYTHONNOUSERSITE=1
export PYTHONPATH="$AOT:$ROOT/python:$VENV/lib/python3.12/site-packages:$ROOT/python/sglang/kernels/aot/python:$OVERLAY"
export LD_LIBRARY_PATH="$VENV/lib/python3.12/site-packages/torch/lib:/usr/local/cuda-12.9/lib64"
export SGLANG_CACHE_DIR=/data/sglang-hicache/gemma4-12b/cache
export HF_HOME=/data/sglang-hicache/gemma4-12b/cache/hf-home
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True

ARGS=(--model-path "$MODEL" --trust-remote-code --host 127.0.0.1 --port "$PORT"
      --log-level info --skip-server-warmup "$@")
printf '%q ' "${ARGS[@]}" > "$OUT/launch-argv.txt"; echo >> "$OUT/launch-argv.txt"

PID=
cleanup() {
  [[ -z $PID ]] || { kill -TERM "$PID" 2>/dev/null || true; for _ in $(seq 1 60); do kill -0 "$PID" 2>/dev/null || break; sleep 1; done; kill -KILL "$PID" 2>/dev/null || true; }
  pkill -TERM -f "sglang.launch_server .*--port $PORT" 2>/dev/null || true
  sleep 2
}
trap cleanup EXIT

"$VENV/bin/python" -u -m sglang.launch_server "${ARGS[@]}" > "$OUT/server.log" 2>&1 &
PID=$!

ready=0
for _ in $(seq 1 600); do
  if ! kill -0 "$PID" 2>/dev/null; then echo "server died" >&2; break; fi
  if curl -sf "http://127.0.0.1:$PORT/health_generate" > /dev/null 2>&1; then ready=1; break; fi
  sleep 2
done
if [[ $ready != 1 ]]; then
  echo "READY_FAILED" | tee "$OUT/status.txt"
  tail -40 "$OUT/server.log" >&2 || true
  exit 2
fi
echo "READY $(date -Is)" | tee "$OUT/status.txt"
nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader > "$OUT/gpu-at-ready.csv"

curl -s "http://127.0.0.1:$PORT/generate" -H 'Content-Type: application/json' \
  -d '{"text":"The capital of France is","sampling_params":{"temperature":0,"max_new_tokens":16}}' \
  > "$OUT/probe.json" || echo "PROBE_FAILED" >> "$OUT/status.txt"
head -c 400 "$OUT/probe.json" >> "$OUT/status.txt"; echo >> "$OUT/status.txt"

# Optional: keep the service up until an external client drops a marker file
# (bounded), so probes that need several requests can drive it directly.
if [[ -n ${RUN12B_HOLD_FILE:-} ]]; then
  for _ in $(seq 1 900); do
    [[ -f $RUN12B_HOLD_FILE ]] && break
    kill -0 "$PID" 2>/dev/null || break
    sleep 1
  done
fi

nvidia-smi --query-gpu=memory.used --format=csv,noheader > "$OUT/gpu-at-end.csv"
echo "DONE $(date -Is)" >> "$OUT/status.txt"
