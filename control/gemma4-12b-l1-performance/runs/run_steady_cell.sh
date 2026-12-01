#!/usr/bin/env bash
# T020.1 — one steady-state c32 cell on the E4B driver (rotate + cached).
#
#   run_steady_cell.sh <chunk> <tag> [port]
#
# The load definition is the E4B one (`t007_steady_c32.py`), not a new harness:
# `rotate` rewrites one prompt token per iteration so every request re-prefills
# `--new-tokens` tokens, `cached` repeats the identical prompt so the radix tier
# serves the whole prefix. Both run back to back against one server lifetime, so
# the pair sees identical pools, chunk size and graph capture.
#
# Resource configuration is identical across chunk sizes on purpose: FULL=131072,
# SWA=49152 (= 32 x (1 window + 1 rotated tail) + 8192 headroom), mf=0.94. The
# first attempt used a 40,960 SWA pool with 1,024-token generations, which the
# pool cannot hold (32 x 2,048 = 65,536); that over-subscription retracted
# requests and crashed the scheduler (documented in the report), so the load is
# the E4B default 256-token rotation on a pool sized for it.
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-hicache
VENV=/home/ubuntu/venvs/sglang-3090
AOT=/data/sglang-hicache/g2-quasar-runs/20261110T-g2-postrope-e5m2-quality/aot-sm86-package
MODEL=/data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf
TOK=/data/sglang-hicache/gemma4-12b/model
DATA=/data/sglang-hicache/gemma4-12b/runs/t020
STEADY=$ROOT/control/gemma4-rtx3090-throughput-scheduling/runs/t007_steady_c32.py
FIXTURE=$DATA/fixtures/steady-1024.json
LOCK=/tmp/f1-r16b-gpu-exclusive.lock
NSYS=/usr/local/bin/nsys

CHUNK=${1:?chunk}
TAG=${2:?tag}
OUT=$DATA/$TAG
PORT=${PORT:-31690}
CLIENTS=${CLIENTS:-32}
FULL=${FULL:-131072}
SWA=${SWA:-49152}
MF=${MF:-0.94}
SECONDS_WIN=${SECONDS_WIN:-90}
NEWTOK=${NEWTOK:-256}
BUDGET=${BUDGET:-1800}

rm -rf "$OUT"; mkdir -p "$OUT"
exec 9>"$LOCK"
flock -n 9 || { echo GPU_LOCK_BUSY | tee "$OUT/status.txt"; exit 90; }
if ss -ltn | grep -q ":$PORT\\b"; then echo "PORT_BUSY $PORT" | tee "$OUT/status.txt"; exit 91; fi

export PYTHONNOUSERSITE=1
export PYTHONPATH="$AOT:$ROOT/python:$VENV/lib/python3.12/site-packages:$ROOT/python/sglang/kernels/aot/python"
export LD_LIBRARY_PATH="$VENV/lib/python3.12/site-packages/torch/lib:/usr/local/cuda-12.9/lib64"
export SGLANG_CACHE_DIR=/data/sglang-hicache/gemma4-12b/cache
export HF_HOME=/data/sglang-hicache/gemma4-12b/cache/hf-home
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_DATASETS_OFFLINE=1
export SGLANG_GGUF_HUMMING=1 SGLANG_FA2_RAGGED_EXTEND=1 SGLANG_T011_BF16_PREFIX_BUDGET_MB=128
export SGLANG_GEMMA4_SWA_POOL_TOKENS="$SWA"

{
  printf 'kind=steady input_len=1024 tag=%s\n' "$TAG"
  printf 'clients=%s window_s=%s new_tokens=%s\n' "$CLIENTS" "$SECONDS_WIN" "$NEWTOK"
  printf 'pinned_full=%s pinned_swa=%s chunk=%s mem_fraction=%s\n' "$FULL" "$SWA" "$CHUNK" "$MF"
  printf 'driver=%s\n' "${STEADY#$ROOT/}"
  printf 'fused_q6k_head=%s\n' "${SGLANG_GGUF_FUSED_Q6K_HEAD:-<code-default:on>}"
  printf 'humming_decode_tuning=%s\n' "${SGLANG_HUMMING_DECODE_TUNING-<code-default:cta2>}"
  printf 'hicache=off (no --enable-hierarchical-cache, no storage backend)\n'
  printf 'git_head=%s\n' "$(git -C "$ROOT" rev-parse HEAD)"
  printf 'started=%s\n' "$(date -u +%FT%TZ)"
} > "$OUT/manifest.txt"

PID= SAMPLER= NSYS_PID=
stop_tree(){ local r=${1:-} s=${2:-TERM} c; [[ -n "$r" ]] || return 0; while read -r c; do stop_tree "$c" "$s"; done < <(pgrep -P "$r" 2>/dev/null || true); kill -s "$s" "$r" 2>/dev/null || true; }
cleanup(){
  local rc=$?
  trap - EXIT TERM INT
  set +e
  [[ -z $SAMPLER ]] || kill -TERM "$SAMPLER" 2>/dev/null
  curl -fsS --max-time 5 "http://127.0.0.1:$PORT/metrics" > "$OUT/metrics-at-stop.prom" 2>/dev/null
  "$NSYS" stop --session="$SESSION" > "$OUT/nsys-stop.log" 2>&1
  [[ -z $NSYS_PID ]] || stop_tree "$NSYS_PID" TERM
  if [[ -n $PID ]]; then
    kill -TERM "$PID" 2>/dev/null
    for _ in $(seq 1 90); do kill -0 "$PID" 2>/dev/null || break; sleep 1; done
    kill -KILL "$PID" 2>/dev/null
  fi
  printf 'exit=%s ended=%s\n' "$rc" "$(date -u +%FT%TZ)" >> "$OUT/manifest.txt"
  exit "$rc"
}
trap cleanup EXIT

SESSION=t0201-${TAG}-$$
"$NSYS" shutdown > /dev/null 2>&1 || true
"$NSYS" launch --session-new="$SESSION" --trace=cuda,nvtx --cuda-graph-trace=node \
  --cuda-event-trace=false --wait=all \
  "$VENV/bin/python" -u -m sglang.launch_server \
  --model-path "$MODEL" --tokenizer-path "$TOK" --trust-remote-code \
  --host 127.0.0.1 --port "$PORT" --context-length 32768 --max-running-requests "$CLIENTS" \
  --max-total-tokens "$FULL" --mem-fraction-static "$MF" \
  --kv-cache-dtype fp8_e5m2 --attention-backend triton \
  --cuda-graph-backend-decode full --cuda-graph-max-bs-decode "$CLIENTS" \
  --disable-prefill-cuda-graph --chunked-prefill-size "$CHUNK" \
  --enable-metrics --skip-server-warmup --log-level info > "$OUT/server.log" 2>&1 &
NSYS_PID=$!
echo "$NSYS_PID" > "$OUT/nsys-launch.pid"
for _ in $(seq 1 900); do
  curl -fsS --max-time 2 "http://127.0.0.1:$PORT/health" >/dev/null 2>&1 && break
  kill -0 "$NSYS_PID" 2>/dev/null || { echo SERVER_DIED | tee "$OUT/status.txt"; exit 2; }
  sleep 1
done
PID=$(pgrep -f "sglang.launch_server .*--port $PORT" | head -1)
echo "READY $(date -Is)" > "$OUT/status.txt"

# Collection has to open *before* the measured window: starting it mid-flight used to
# produce a report with no CUPTI kernel rows at all (T020 lesson).
"$NSYS" start --session="$SESSION" -o "$OUT/t020-window" > "$OUT/nsys-start.log" 2>&1 \
  || printf 'NSYS_START_FAILED\n' >> "$OUT/nsys-start.log"

# GPU sampler: duty cycle and memory-controller utilisation from NVML.
sample_gpu(){
  nvidia-smi --query-gpu=timestamp,utilization.gpu,utilization.memory,memory.used \
    --format=csv,noheader,nounits -lms 500 > "$OUT/gpu-$1.csv" 2>/dev/null &
  echo $!
}
scrape(){ curl -fsS --max-time 5 "http://127.0.0.1:$PORT/metrics" 2>/dev/null || true; }

for phase in rotate cached; do
  scrape > "$OUT/metrics-$phase-before.prom"
  SAMPLER=$(sample_gpu "$phase")
  ( cd "$ROOT" && exec timeout -k 20 "$BUDGET" "$VENV/bin/python" \
      control/gemma4-rtx3090-throughput-scheduling/runs/t007_steady_c32.py \
      --url "http://127.0.0.1:$PORT" --fixture "$FIXTURE" --out "$OUT/steady-$phase.json" \
      --clients "$CLIENTS" --seconds "$SECONDS_WIN" --new-tokens "$NEWTOK" \
      --variant "$phase" --warmup-seconds 20 ) > "$OUT/steady-$phase.log" 2>&1
  kill -TERM "$SAMPLER" 2>/dev/null || true; SAMPLER=
  scrape > "$OUT/metrics-$phase-after.prom"
  printf 'phase %s done %s\n' "$phase" "$(date -u +%FT%TZ)" >> "$OUT/status.txt"
done

printf 'DONE %s\n' "$(date -u +%FT%TZ)" >> "$OUT/status.txt"
