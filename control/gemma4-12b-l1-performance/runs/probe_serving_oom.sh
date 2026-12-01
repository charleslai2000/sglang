#!/usr/bin/env bash
# T020 — bounded probe for the official serving client's host-memory behaviour.
#
#   probe_serving_oom.sh <input_len> <num_prompts> <tag>
#
# Starts the same L1-only service as `run_official_cell.sh`, then runs
# `sglang.benchmark.serving` with a 12 GiB virtual-memory cap and unbuffered
# output, so an allocation blow-up raises MemoryError with a traceback instead of
# being silently OOM-killed. Samples the client RSS while it runs.
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-hicache
VENV=/home/ubuntu/venvs/sglang-3090
AOT=/data/sglang-hicache/g2-quasar-runs/20261110T-g2-postrope-e5m2-quality/aot-sm86-package
MODEL=/data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf
TOK=/data/sglang-hicache/gemma4-12b/model
DATA=/data/sglang-hicache/gemma4-12b/runs/t020
LOCK=/tmp/f1-r16b-gpu-exclusive.lock
LEN=${1:?input_len}
NP=${2:?num_prompts}
TAG=${3:?tag}
OUT=$DATA/$TAG
PORT=${PORT:-31660}
CLIENTS=${CLIENTS:-32}
VMSZ=${VMSZ:-12000000}

rm -rf "$OUT"; mkdir -p "$OUT"
exec 9>"$LOCK"
flock -n 9 || { echo GPU_LOCK_BUSY | tee "$OUT/status.txt"; exit 90; }

export PYTHONNOUSERSITE=1
export PYTHONPATH="$AOT:$ROOT/python:$VENV/lib/python3.12/site-packages:$ROOT/python/sglang/kernels/aot/python"
export LD_LIBRARY_PATH="$VENV/lib/python3.12/site-packages/torch/lib:/usr/local/cuda-12.9/lib64"
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_DATASETS_OFFLINE=1
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
export SGLANG_GGUF_HUMMING=1 SGLANG_FA2_RAGGED_EXTEND=1 SGLANG_T011_BF16_PREFIX_BUDGET_MB=128
export SGLANG_GEMMA4_SWA_POOL_TOKENS=40960

PID=
cleanup(){
  local rc=$?
  trap - EXIT TERM INT
  set +e
  [[ -z $PID ]] || { kill -TERM "$PID" 2>/dev/null; for _ in $(seq 1 60); do kill -0 "$PID" 2>/dev/null || break; sleep 1; done; kill -KILL "$PID" 2>/dev/null; }
  pkill -TERM -f "sglang.launch_server .*--port $PORT" 2>/dev/null
  sleep 2
  exit "$rc"
}
trap cleanup EXIT

"$VENV/bin/python" -u -m sglang.launch_server \
  --model-path "$MODEL" --tokenizer-path "$TOK" --trust-remote-code \
  --host 127.0.0.1 --port "$PORT" --context-length 32768 --max-running-requests "$CLIENTS" \
  --max-total-tokens 131072 --mem-fraction-static 0.94 \
  --kv-cache-dtype fp8_e5m2 --attention-backend triton \
  --cuda-graph-backend-decode full --cuda-graph-max-bs-decode "$CLIENTS" \
  --disable-prefill-cuda-graph --chunked-prefill-size 2048 \
  --enable-metrics --skip-server-warmup --log-level info > "$OUT/server.log" 2>&1 &
PID=$!
for _ in $(seq 1 900); do
  curl -fsS --max-time 2 "http://127.0.0.1:$PORT/health" >/dev/null 2>&1 && break
  kill -0 "$PID" 2>/dev/null || { echo SERVER_DIED | tee "$OUT/status.txt"; exit 2; }
  sleep 1
done
echo "READY $(date -Is)" > "$OUT/status.txt"

( if [[ $VMSZ != 0 ]]; then ulimit -v "$VMSZ"; fi; cd "$ROOT" && exec "$VENV/bin/python" -u -m sglang.benchmark.serving \
    --backend sglang --base-url "http://127.0.0.1:$PORT" --model "$MODEL" \
    --dataset-name custom --dataset-path "$DATA/fixtures/prompt-$LEN.jsonl" \
    --num-prompts "$NP" --request-rate inf --max-concurrency "$CLIENTS" \
    --sharegpt-output-len 256 --cache-report --seed 42 ) > "$OUT/client.log" 2>&1 &
CLIENT=$!
( while kill -0 "$CLIENT" 2>/dev/null; do
    awk '/VmRSS/{print strftime("%H:%M:%S"), $2/1024 " MiB"}' /proc/$CLIENT/status 2>/dev/null
    sleep 2
  done > "$OUT/client-rss.txt" ) &
SAMPLER=$!
set +e
wait "$CLIENT"; RC=$?
set -e
kill "$SAMPLER" 2>/dev/null || true
printf 'client_exit=%s\n' "$RC" >> "$OUT/status.txt"
tail -25 "$OUT/client.log"
exit 0
