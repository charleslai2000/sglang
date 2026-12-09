#!/usr/bin/env bash
# T020 — one L1-only official-benchmark cell on the 12B GGUF.
#
#   run_official_cell.sh <batch|serving> <input_len> <tag>
#
# L2/L3 are off (no --enable-hierarchical-cache, no storage backend). The service
# runs under the project GPU lock, inside an nsys session whose collection window
# covers only the client run, so the trace holds the measured decode steps and
# not the startup weight load. Every pool value is pinned and recorded; KV
# capacity is allowed to shrink for this goal.
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-1.0
VENV=/home/ubuntu/venvs/sglang-v1.0-m02
AOT=/home/ubuntu/workspaces/3rdparty/sglang-1.0/python/sglang/kernels/aot/python
MODEL=/data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf
TOK=/data/sglang-hicache/gemma4-12b/model
DATA=/data/sglang-hicache/gemma4-12b/runs/t020
LOCK=/tmp/f1-r16b-gpu-exclusive.lock
NSYS=/usr/local/bin/nsys

KIND=${1:?batch|serving}
LEN=${2:?input length}
TAG=${3:?tag}
OUT=${OUT:-$DATA/$TAG}
PORT=${PORT:-31640}
CLIENTS=${CLIENTS:-32}
OUTLEN=${OUTLEN:-128}
NPROMPT=${NPROMPT:-320}
SERV_OUTLEN=${SERV_OUTLEN:-256}
BUDGET=${BUDGET:-1200}
# SERV_DATASET=custom  -> the exact-length fixture shared by every request (all-hot)
# SERV_DATASET=random  -> 320 distinct random prompts of exactly LEN tokens (cold)
SERV_DATASET=${SERV_DATASET:-custom}

# Pool envelope per cell (measured requirement in the plan, plus headroom).
case "$KIND:$LEN" in
  serving:64|serving:1024) FULL=131072; SWA=40960;  CHUNK=2048; MF=0.94 ;;
  batch:1024)              FULL=65536;  SWA=40960;  CHUNK=512;  MF=0.94 ;;
  batch:8192)              FULL=294912; SWA=51200;  CHUNK=512;  MF=0.94 ;;
  batch:16384)             FULL=557056; SWA=51200;  CHUNK=512;  MF=0.94 ;;
  batch:30000)             FULL=999424; SWA=45056;  CHUNK=256;  MF=0.94 ;;
  *) echo "no pool table entry for $KIND:$LEN" >&2; exit 2 ;;
esac
# T020.1: the chunk size is the variable under test in the prefill pair, so it can
# be overridden without touching the pool envelope.
CHUNK=${CHUNK_OVERRIDE:-$CHUNK}
# T020.1: capacity is a free variable in the L1-only setting, so a cell may trade
# FULL capacity for SWA capacity (the sliding pool is what limits how many
# requests can prefill concurrently while the rest decode).
FULL=${FULL_OVERRIDE:-$FULL}
SWA=${SWA_OVERRIDE:-$SWA}

rm -rf "$OUT"; mkdir -p "$OUT"
exec 9>"$LOCK"
flock -n 9 || { echo GPU_LOCK_BUSY | tee "$OUT/status.txt"; exit 90; }
if ss -ltn | grep -q ":$PORT\\b"; then echo "PORT_BUSY $PORT" | tee "$OUT/status.txt"; exit 91; fi

export PYTHONNOUSERSITE=1
export PYTHONPATH="$AOT:$ROOT/python:$VENV/lib/python3.12/site-packages:$ROOT/python/sglang/kernels/aot/python"
CUDA=/home/ubuntu/venvs/sglang-v1.0-m02/lib/python3.12/site-packages/nvidia/cu13
export LD_LIBRARY_PATH="$VENV/lib/python3.12/site-packages/tvm_ffi/lib:$VENV/lib/python3.12/site-packages/torch/lib:$CUDA/lib"
export SGLANG_CACHE_DIR=/data/sglang-hicache/gemma4-12b/cache
export HF_HOME=/data/sglang-hicache/gemma4-12b/cache/hf-home
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
# The checkpoint, tokenizer and config are all local. Without this the official
# client blocks on unauthenticated HF Hub lookups (observed: >60 s stall after
# /flush_cache, before the first /generate), which is a harness artefact, not a
# property of the deployment.
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_DATASETS_OFFLINE=1
export SGLANG_GGUF_HUMMING=1
export SGLANG_FA2_RAGGED_EXTEND=0
export SGLANG_GEMMA4_SWA_POOL_TOKENS="$SWA"
export SGLANG_KERNEL_COMMON_OPS_PATH=/home/ubuntu/workspaces/3rdparty/.s3-build/sgl-kernel-v1m02-sm86-gguf/sm86/common_ops.so
export SGLANG_GGUF_FUSED_Q6K_HEAD=1 SGLANG_HUMMING_DECODE_TUNING=cta2

ARGS=(--model-path "$MODEL" --tokenizer-path "$TOK" --trust-remote-code
      --host 127.0.0.1 --port "$PORT"
      --context-length 32768 --max-running-requests "$CLIENTS"
      --max-total-tokens "$FULL" --mem-fraction-static "$MF"
      --kv-cache-dtype fp8_e5m2 --attention-backend triton
      --cuda-graph-backend-decode full --cuda-graph-max-bs-decode "$CLIENTS"
      --disable-prefill-cuda-graph --chunked-prefill-size "$CHUNK"
      --enable-metrics --skip-server-warmup --log-level info)
printf '%q ' "${ARGS[@]}" > "$OUT/launch-argv.txt"; echo >> "$OUT/launch-argv.txt"
{
  printf 'kind=%s input_len=%s tag=%s\n' "$KIND" "$LEN" "$TAG"
  printf 'clients=%s outlen=%s n_prompts=%s budget_s=%s share=%s\n' "$CLIENTS" "$OUTLEN" "$NPROMPT" "$BUDGET" "${SHARE:-0}"
  printf 'pinned_full=%s pinned_swa=%s chunk=%s mem_fraction=%s\n' "$FULL" "$SWA" "$CHUNK" "$MF"
  printf 'serv_dataset=%s serv_outlen=%s\n' "${SERV_DATASET:-n/a}" "$SERV_OUTLEN"
  printf 'fused_q6k_head=%s\n' "${SGLANG_GGUF_FUSED_Q6K_HEAD:-<code-default:on>}"
  printf 'humming_decode_tuning=%s\n' "${SGLANG_HUMMING_DECODE_TUNING-<code-default:cta2>}"
  printf 'hicache=off (no --enable-hierarchical-cache, no storage backend)\n'
  printf 'humming=1 fa2=1 prefix_budget_mb=128 swa_pool_env=%s\n' "$SWA"
  printf 'git_head=%s\n' "$(git -C "$ROOT" rev-parse HEAD)"
  printf 'started=%s\n' "$(date -u +%FT%TZ)"
} > "$OUT/manifest.txt"

SESSION=t020-${TAG}-$$
NSYS_PID= BENCH_PID=
stop_tree(){ local r=${1:-} s=${2:-TERM} c; [[ -n "$r" ]] || return 0; while read -r c; do stop_tree "$c" "$s"; done < <(pgrep -P "$r" 2>/dev/null || true); kill -s "$s" "$r" 2>/dev/null || true; }
cleanup(){
  local rc=$?
  trap - EXIT TERM INT
  set +e
  [[ -z $BENCH_PID ]] || { kill -TERM "$BENCH_PID" 2>/dev/null; wait "$BENCH_PID" 2>/dev/null; }
  curl -fsS --max-time 5 "http://127.0.0.1:$PORT/metrics" > "$OUT/metrics-at-stop.prom" 2>/dev/null
  "$NSYS" stop --session="$SESSION" > "$OUT/nsys-stop-cleanup.log" 2>&1
  [[ -z $NSYS_PID ]] || stop_tree "$NSYS_PID" TERM
  pkill -TERM -f "sglang.launch_server .*--port $PORT" 2>/dev/null
  for _ in $(seq 1 60); do pgrep -f "sglang.launch_server .*--port $PORT" >/dev/null || break; sleep 1; done
  pkill -KILL -f "sglang.launch_server .*--port $PORT" 2>/dev/null
  [[ -z $NSYS_PID ]] || kill -KILL "$NSYS_PID" 2>/dev/null
  pkill -KILL -f "start-agent --session-name $SESSION" 2>/dev/null
  "$NSYS" shutdown > "$OUT/nsys-shutdown.log" 2>&1
  nvidia-smi --query-gpu=timestamp,utilization.gpu,memory.used,memory.total --format=csv > "$OUT/gpu-after.csv" 2>&1
  ss -ltnp | grep ":$PORT\\b" > "$OUT/port-after.txt" 2>&1 || true
  printf 'exit=%s ended=%s\n' "$rc" "$(date -u +%FT%TZ)" >> "$OUT/manifest.txt"
  exit "$rc"
}
trap cleanup EXIT
trap 'exit 143' TERM
trap 'exit 130' INT

"$NSYS" shutdown > /dev/null 2>&1 || true
"$NSYS" launch --session-new="$SESSION" --trace=cuda,nvtx --cuda-graph-trace=node \
  --cuda-event-trace=false --wait=all \
  "$VENV/bin/python" -u -m sglang.launch_server "${ARGS[@]}" > "$OUT/server.log" 2>&1 &
NSYS_PID=$!
echo "$NSYS_PID" > "$OUT/nsys-launch.pid"

ready=0
for _ in $(seq 1 900); do
  if curl -fsS --max-time 2 "http://127.0.0.1:$PORT/health" >/dev/null 2>&1; then ready=1; break; fi
  kill -0 "$NSYS_PID" 2>/dev/null || { echo SERVER_DIED | tee "$OUT/status.txt"; tail -60 "$OUT/server.log"; exit 2; }
  sleep 1
done
if [[ $ready != 1 ]]; then echo READY_FAILED | tee "$OUT/status.txt"; tail -60 "$OUT/server.log"; exit 2; fi
echo "READY $(date -Is)" > "$OUT/status.txt"
curl -fsS --max-time 20 "http://127.0.0.1:$PORT/server_info" > "$OUT/server-info.json"
curl -fsS --max-time 20 "http://127.0.0.1:$PORT/model_info" > "$OUT/model-info.json" 2>/dev/null || true
curl -fsS --max-time 20 "http://127.0.0.1:$PORT/metrics" > "$OUT/metrics-at-start.prom"
grep -E 'max_total_num_tokens|swa|Gemma4 owner KV sizing|Capture|graph' "$OUT/server.log" | head -40 > "$OUT/kv-sizing.txt" || true
nvidia-smi --query-gpu=timestamp,utilization.gpu,memory.used,memory.total --format=csv > "$OUT/gpu-ready.csv"

# Warm the graph buckets and the tokenizer path before the measured window.
"$VENV/bin/python" - "$PORT" <<'WARM'
import json, sys, urllib.request
port = sys.argv[1]
body = json.dumps({"text": "warm up", "sampling_params": {"temperature": 0, "max_new_tokens": 8}}).encode()
req = urllib.request.Request(f"http://127.0.0.1:{port}/generate", data=body, headers={"Content-Type": "application/json"})
print(urllib.request.urlopen(req, timeout=300).read()[:200])
WARM
curl -fsS --max-time 20 "http://127.0.0.1:$PORT/metrics" > "$OUT/metrics-at-warm.prom"

# Collection must start BEFORE the measured batch: starting it while the target
# is already replaying the decode graph yields a trace with no kernel records on
# this nsys build ("Collection stop is not allowed in this state", empty report).
# The whole client run is therefore recorded and the analyser keeps everything
# from the first decode-attention kernel onwards, which is exactly the decode
# phase.
"$NSYS" start --session="$SESSION" -o "$OUT/t020-window" > "$OUT/nsys-start.log" 2>&1 \
  || printf 'NSYS_START_FAILED\n' >> "$OUT/nsys-start.log"
echo "window_start=$(date -Is)" > "$OUT/window.txt"

set +e
if [[ $KIND == batch ]]; then
  FIX=$DATA/fixtures/prompt-$LEN.txt
  SHARE_ARGS=()
  # SHARE=1 gives every request the same prompt (warm prefix, 100% cache hit);
  # SHARE=0 gives 32 distinct random prompts, i.e. 32 distinct KV contexts, which
  # is the harder and more realistic decode load.
  if [[ ${SHARE:-0} == 1 ]]; then SHARE_ARGS=(--fixed-prompt-file "$FIX"); fi
  ( cd "$ROOT" && exec timeout -k 30 "$BUDGET" "$VENV/bin/python" -m sglang.benchmark.one_batch_server \
      --base-url "http://127.0.0.1:$PORT" --model-path "$MODEL" --local-tokenizer-path "$TOK" \
      --batch-size "$CLIENTS" --input-len "$LEN" --output-len "$OUTLEN" \
      --dataset-name random --parallel-batch --skip-warmup \
      "${SHARE_ARGS[@]}" \
      --result-filename "$OUT/one-batch.jsonl" --no-append-to-github-summary ) \
    > "$OUT/client.log" 2>&1 &
else
  FIX=$DATA/fixtures/prompt-$LEN.jsonl
  if [[ $SERV_DATASET == random ]]; then
    DS_ARGS=(--dataset-name random --random-input-len "$LEN" --random-output-len "$SERV_OUTLEN" --random-range-ratio 1.0)
  else
    DS_ARGS=(--dataset-name custom --dataset-path "$FIX" --sharegpt-output-len "$SERV_OUTLEN")
  fi
  ( cd "$ROOT" && exec timeout -k 30 "$BUDGET" "$VENV/bin/python" -m sglang.benchmark.serving \
      --backend sglang --base-url "http://127.0.0.1:$PORT" --model "$MODEL" \
      "${DS_ARGS[@]}" \
      --num-prompts "$NPROMPT" --request-rate inf --max-concurrency "$CLIENTS" \
      --cache-report --seed 42 ) \
    > "$OUT/client.log" 2>&1 &
fi
BENCH_PID=$!
wait "$BENCH_PID"; BENCH_RC=$?
BENCH_PID=
set -e
printf 'client_exit=%s\n' "$BENCH_RC" > "$OUT/client-exit.txt"

"$NSYS" stop --session="$SESSION" > "$OUT/nsys-stop.log" 2>&1 || true
echo "window_end=$(date -Is)" >> "$OUT/window.txt"
curl -fsS --max-time 20 "http://127.0.0.1:$PORT/metrics" > "$OUT/metrics-at-end.prom" || true
echo "DONE rc=$BENCH_RC $(date -Is)" >> "$OUT/status.txt"
[[ $BENCH_RC == 0 ]] || exit 4
