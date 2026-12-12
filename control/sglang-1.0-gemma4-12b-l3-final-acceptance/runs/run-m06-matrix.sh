#!/usr/bin/env bash
# M06 final three-tier matrix: six sequential cells, one service lifecycle each.
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-1.0
VENV=/home/ubuntu/venvs/sglang-v1.0-m02
MODEL=/data/sglang-hicache/gemma4-12b/model
GGUF=$MODEL/gemma-4-12b-it-qat-q4_0.gguf
DATASET=/data/sglang-hicache/datasets/ShareGPT_V3_unfiltered_cleaned_split.json
AOT=$ROOT/python/sglang/kernels/aot/python
AUX=$ROOT/control/sglang-1.0-gemma4-12b-l3-extent-migration/runs/kvcacheio-aux/build/lib/sglang_kvcacheio_aux.so
AUX_PY=$ROOT/control/sglang-1.0-gemma4-12b-l3-extent-migration/runs/kvcacheio-aux/python
COMMON_OPS=/home/ubuntu/workspaces/3rdparty/.s3-build/sgl-kernel-v1m02-sm86-gguf/sm86/common_ops.so
BENCH=$ROOT/benchmark/hicache/bench_multiturn.py
LOCK=/tmp/f1-r16b-gpu-exclusive.lock
PORT=${PORT:-31690}
OUT=${1:?usage: run-m06-matrix.sh <new-output-dir>}
CELL_TIMEOUT=${CELL_TIMEOUT:-11000}
BENCH_TIMEOUT=${BENCH_TIMEOUT:-10000}
DRAIN_TIMEOUT=${DRAIN_TIMEOUT:-1800}
MIN_FREE_KB=125829120 # 120 GiB: two 32 GiB L3 stores + WAL + 8 GiB guards
LOGICAL_EXTENT=$((32*1024*1024*1024))
FILE_SIZE=$LOGICAL_EXTENT
MAX_SIZE=$LOGICAL_EXTENT
MIN_FREE_SPACE=$((8*1024*1024*1024))
if [[ -e "$OUT" && "${M06_RESUME:-0}" != "1" ]]; then echo "OUTPUT_EXISTS $OUT" >&2; exit 94; fi
[[ -r "$GGUF" && -r "$MODEL/config.json" && -r "$DATASET" && -r "$BENCH" ]] || { echo INPUT_MISSING >&2; exit 96; }
[[ -r "$COMMON_OPS" && -r "$AUX" ]] || { echo KERNEL_ARTIFACT_MISSING >&2; exit 97; }
mkdir -p "$OUT/cells"
exec 9>"$LOCK"
flock -n 9 || { echo GPU_LOCK_BUSY >"$OUT/status.txt"; exit 90; }
ss -ltn | grep -q ":$PORT\b" && { echo PORT_BUSY >"$OUT/status.txt"; exit 91; }
ps -eo pid,args | grep -E 'sglang.launch_server|bench_multiturn.py' | grep -v grep >"$OUT/preexisting.txt" || true
[[ ! -s "$OUT/preexisting.txt" ]] || { echo ACTIVE_WORKLOAD_FOUND >"$OUT/status.txt"; exit 93; }
GPU_MIB=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | head -1 | tr -d ' ')
[[ "$GPU_MIB" =~ ^[0-9]+$ ]] && (( GPU_MIB <= 128 )) || { echo "GPU_NOT_IDLE $GPU_MIB" >"$OUT/status.txt"; exit 92; }
FREE_KB=$(df -Pk "$OUT" | awk 'NR==2 {print $4}')
[[ "$FREE_KB" =~ ^[0-9]+$ ]] && (( FREE_KB >= MIN_FREE_KB )) || { echo "STORAGE_FREE_LOW $FREE_KB" >"$OUT/status.txt"; exit 98; }
printf 'start=%s\nhead=%s\nbranch=%s\nport=%s\ndriver_pid=%s\nfree_kb=%s\nextent_logical_bytes=%s\nextent_file_size=%s\nextent_max_size=%s\nextent_min_free=%s\n' \
  "$(date -Is)" "$(git -C "$ROOT" rev-parse HEAD)" "$(git -C "$ROOT" branch --show-current)" \
  "$PORT" "$$" "$FREE_KB" "$LOGICAL_EXTENT" "$FILE_SIZE" "$MAX_SIZE" "$MIN_FREE_SPACE" >"$OUT/intent.txt"
printf 'workloads=c8:40x20,1024/256 long:96x5,5000/256\nseed=42 rate=8 max_parallel=64 fixed_history=1\n' >>"$OUT/intent.txt"

export PYTHONNOUSERSITE=1 PYTHONPATH="$AUX_PY:$AOT:$ROOT/python"
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
CUDA=$VENV/lib/python3.12/site-packages/nvidia/cu13
export LD_LIBRARY_PATH="$VENV/lib/python3.12/site-packages/tvm_ffi/lib:$VENV/lib/python3.12/site-packages/torch/lib:$CUDA/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export SGLANG_CACHE_DIR=/data/sglang-hicache/gemma4-12b/cache HF_HOME=/data/sglang-hicache/gemma4-12b/cache/hf-home
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_DATASETS_OFFLINE=1
export SGLANG_GGUF_HUMMING=1 SGLANG_GGUF_FUSED_Q6K_HEAD=1 SGLANG_HUMMING_DECODE_TUNING=cta2
export SGLANG_GEMMA4_SWA_POOL_TOKENS=40960 SGLANG_FA2_RAGGED_EXTEND=0
export SGLANG_UNIFIED_RADIX_TREE_CORE_BACKEND=rust SGLANG_RUST_BUILD_MODE=auto
export SGLANG_HICACHE_SKIP_HOST_DUPLICATE_RECLAIM=1 SGLANG_L3_NATIVE_WRITE_PATH=0
export SGLANG_KVCACHEIO_AUX_PATH="$AUX" SGLANG_KERNEL_COMMON_OPS_PATH="$COMMON_OPS"
export SGLANG_ENABLE_METRICS_DEVICE_TIMER=1
export SGLANG_HICACHE_EXTENT_BACKEND_WAL_CHECKPOINT_SECONDS=10
export SGLANG_HICACHE_EXTENT_IO_TRACE=1

SERVER_PID=
CURRENT_DIR=$OUT
stop_service() {
  local pid=$1 dir=$2 rc=0
  set +e
  printf 'stop_requested=%s\ntarget=%s\n' "$(date -Is)" "$pid" >"$dir/stop.txt"
  kill -TERM -- -"$pid" 2>/dev/null || kill -TERM "$pid" 2>/dev/null
  for _ in $(seq 1 180); do
    kill -0 "$pid" 2>/dev/null || { rc=0; break; }
    [[ "$(ps -o stat= -p "$pid" 2>/dev/null | tr -d ' ')" == Z* ]] && { rc=0; break; }
    sleep 1
  done
  if kill -0 "$pid" 2>/dev/null; then
    kill -KILL -- -"$pid" 2>/dev/null || kill -KILL "$pid" 2>/dev/null
    rc=1
  fi
  wait "$pid" 2>/dev/null || true
  for _ in $(seq 1 60); do ss -ltn | grep -q ":$PORT\b" || break; sleep 1; done
  ss -ltnp | grep ":$PORT\b" >"$dir/port-after.txt" 2>&1 || true
  ps -eo pid,ppid,pgid,stat,etime,args | grep -F -- "--port $PORT" | grep -v grep >"$dir/processes-after.txt" || true
  [[ ! -s "$dir/port-after.txt" && ! -s "$dir/processes-after.txt" ]] || rc=1
  printf 'stop_reaped=%s rc=%s\n' "$(date -Is)" "$rc" >>"$dir/stop.txt"
  SERVER_PID=
  set -e
  return "$rc"
}
cleanup() {
  local rc=$? crc=0
  trap - EXIT INT TERM
  set +e
  if [[ -n "$SERVER_PID" ]]; then stop_service "$SERVER_PID" "$CURRENT_DIR" || crc=$?; fi
  nvidia-smi --query-gpu=timestamp,memory.used,utilization.gpu --format=csv >"$OUT/gpu-after.csv"
  flock -u 9
  printf 'end=%s exit=%s cleanup_exit=%s\n' "$(date -Is)" "$rc" "$crc" >>"$OUT/intent.txt"
  if (( rc == 0 && crc != 0 )); then rc=$crc; fi
  exit "$rc"
}
trap cleanup EXIT
trap 'exit 143' TERM
trap 'exit 130' INT

metric_total() { # name
  curl -fsS --max-time 10 "http://127.0.0.1:$PORT/metrics" 2>/dev/null | \
    awk -v n="$1" '$0 ~ "^"n"([ {]|$)" {s+=$NF} END {printf "%.0f", s+0}'
}
wait_health() {
  for _ in $(seq 1 900); do
    curl -fsS --max-time 2 "http://127.0.0.1:$PORT/health_generate" >/dev/null 2>&1 && return 0
    kill -0 "$SERVER_PID" 2>/dev/null || return 2
    sleep 1
  done
  return 1
}
parse_capacity() { # dir
  local dir=$1 log="$1/server.log"
  local full swa host_kv host_swa extent
  full=$(grep 'Full KV Cache is allocated' "$log" | tail -1 | grep -oE '#tokens: [0-9]+' | awk '{print $2}' || true)
  swa=$(grep 'SWA KV Cache is allocated' "$log" | tail -1 | grep -oE '#tokens: [0-9]+' | awk '{print $2}' || true)
  host_kv=$(grep -E 'Allocating (full|kv) hierarchical KV host pool' "$log" | tail -1 | sed -E 's/.*: ([0-9]+) tokens, ([0-9.]+) GB.*/\1 \2/' || true)
  host_swa=$(grep -E 'Allocating swa hierarchical KV host pool' "$log" | tail -1 | sed -E 's/.*: ([0-9]+) tokens, ([0-9.]+) GB.*/\1 \2/' || true)
  extent=$(grep -E 'ExtentFileBackend initialized|slots=.*max_size=' "$log" | tail -1 || true)
  printf '{"full_device_tokens": "%s", "swa_device_tokens": "%s", "host_kv": "%s", "host_swa": "%s", "extent_init": "%s"}\n' \
    "$full" "$swa" "$host_kv" "$host_swa" "${extent//\"/\'}" >"$dir/capacity.json"
  [[ "$full" == "1123829" && "$swa" == "40960" ]] || { echo "POOL_MISMATCH full=$full swa=$swa" >&2; return 1; }
  if [[ "$dir" != *-l1 ]]; then
    [[ -n "$host_kv" && -n "$host_swa" ]] || { echo "HOST_POOL_LOG_MISSING" >&2; return 1; }
  fi
}
drain_cache() { # dir tier
  local dir=$1 tier=$2 t0=$SECONDS last="" stable=0 backup d2h writes
  if [[ "$tier" == "l1" ]]; then
    printf 'drain_seconds=0\ndrain_stable=1\n' >"$dir/drain.txt"; return 0
  fi
  while (( SECONDS - t0 < DRAIN_TIMEOUT )); do
    backup=$(metric_total 'sglang:backuped_tokens_total' || echo 0)
    d2h=$(metric_total 'sglang:hicache_backup_bytes_total' || echo 0)
    writes=$(grep -c 'evt=extent_write' "$dir/server.log" 2>/dev/null || true)
    key="$backup:$d2h:$writes"
    if [[ "$key" == "$last" ]]; then stable=$((stable+1)); else stable=0; last="$key"; fi
    if (( stable >= 15 )); then
      sleep 5
      printf 'drain_seconds=%s\ndrain_stable=1\nbackuped=%s\nd2h_bytes=%s\nextent_writes=%s\n' \
        "$((SECONDS-t0))" "$backup" "$d2h" "$writes" >"$dir/drain.txt"
      return 0
    fi
    sleep 2
  done
  printf 'drain_seconds=%s\ndrain_stable=0\nbackuped=%s\nd2h_bytes=%s\nextent_writes=%s\n' \
    "$((SECONDS-t0))" "${backup:-0}" "${d2h:-0}" "${writes:-0}" >"$dir/drain.txt"
  echo DRAIN_TIMEOUT >&2
  return 1
}

run_cell() {
  local workload=$1 tier=$2 clients rounds req_len
  if [[ "${M06_SMOKE:-0}" == "1" ]]; then
    clients=4; rounds=2; req_len=1024
  elif [[ "$workload" == "c8" ]]; then
    clients=40; rounds=20; req_len=1024
  else
    clients=96; rounds=5; req_len=5000
  fi
  local cell="$workload-$tier" dir="$OUT/cells/$workload-$tier"
  CURRENT_DIR=$dir
  mkdir -p "$dir/request-metrics"
  [[ ! -e "$dir/server.log" ]] || { echo "CELL_DIRTY $dir" >&2; return 94; }
  local free_kb; free_kb=$(df -Pk "$OUT" | awk 'NR==2 {print $4}')
  (( free_kb >= MIN_FREE_KB )) || { echo "CELL_DISK_LOW $cell $free_kb" >"$dir/status.txt"; return 98; }
  ss -ltn | grep -q ":$PORT\b" && { echo PORT_BUSY >"$dir/status.txt"; return 91; }
  GPU_MIB=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | head -1 | tr -d ' ')
  (( GPU_MIB <= 128 )) || { echo "GPU_NOT_IDLE $GPU_MIB" >"$dir/status.txt"; return 92; }
  printf 'cell=%s workload=%s tier=%s clients=%s rounds=%s req_len=%s out_len=256 begin=%s\n' \
    "$cell" "$workload" "$tier" "$clients" "$rounds" "$req_len" "$(date -Is)" >"$dir/intent.txt"
  printf 'seed=42 rate=8 max_parallel=64 distribution=poisson fixed_history=1\n' >>"$dir/intent.txt"

  local args=(
    --model-path "$GGUF" --tokenizer-path "$MODEL" --served-model-name gemma4-12b
    --host 127.0.0.1 --port "$PORT" --tp-size 1 --device cuda
    --kv-cache-dtype fp8_e5m2 --attention-backend triton --mem-fraction-static .96
    --max-total-tokens 1146880 --context-length 32768 --max-running-requests 32
    --swa-full-tokens-ratio .8 --cuda-graph-backend-decode full --cuda-graph-max-bs-decode 32
    --disable-prefill-cuda-graph --chunked-prefill-size 2048
    --trust-remote-code --load-format gguf --skip-server-warmup --enable-metrics
    --log-level info --decode-log-interval 40
    --export-metrics-to-file --export-metrics-to-file-dir "$dir/request-metrics"
  )
  if [[ "$tier" != "l1" ]]; then
    args+=(--enable-hierarchical-cache --hicache-size 8 --hicache-write-policy write_back
           --hicache-host-memory-mode cache --hicache-io-backend kernel --hicache-mem-layout page_first)
  fi
  if [[ "$tier" == "l3" ]]; then
    args+=(--hicache-io-backend direct --hicache-mem-layout page_first_direct
           --hicache-storage-backend extent --hicache-storage-key-scheme rank-suffix
           --hicache-storage-prefetch-policy wait_complete
           --hicache-storage-backend-extra-config "{\"storage_dir\":\"$dir/extent\",\"extent_size\":67108864,\"file_size\":$FILE_SIZE,\"max_size\":$MAX_SIZE,\"min_free_space\":$MIN_FREE_SPACE,\"wal_checkpoint_seconds\":10}")
  fi
  { printf '%q ' "$VENV/bin/python" -m sglang.launch_server "${args[@]}" | sed 's/ $//'; printf '\n'; } >"$dir/launch-argv.txt"
  setsid /usr/bin/timeout --signal=TERM --kill-after=90s "$CELL_TIMEOUT" \
    "$VENV/bin/python" -m sglang.launch_server "${args[@]}" >"$dir/server.log" 2>&1 &
  SERVER_PID=$!
  printf 'server_group=%s started=%s\n' "$SERVER_PID" "$(date -Is)" >"$dir/manifest.txt"
  if ! wait_health; then
    echo SERVER_NOT_READY >"$dir/status.txt"; tail -120 "$dir/server.log" >"$dir/server-tail.txt"; return 2
  fi
  curl -fsS --max-time 20 "http://127.0.0.1:$PORT/model_info" >"$dir/model-info.json" || true
  curl -fsS --max-time 20 "http://127.0.0.1:$PORT/metrics" >"$dir/metrics-at-start.prom"
  parse_capacity "$dir" || return 3
  if [[ "$tier" == "l3" ]]; then
    local l2cap="$OUT/cells/$workload-l2/capacity.json"
    [[ -r "$l2cap" ]] || { echo "L2_CAPACITY_MISSING" >"$dir/status.txt"; return 3; }
    "$VENV/bin/python" - "$l2cap" "$dir/capacity.json" <<'PY' || { echo "L2_L3_HOST_CAPACITY_MISMATCH" >"$dir/status.txt"; return 3; }
import json, sys
a=json.load(open(sys.argv[1])); b=json.load(open(sys.argv[2]))
for k in ("host_kv", "host_swa"):
    if a.get(k) != b.get(k):
        raise SystemExit(f"{k}: L2={a.get(k)!r} L3={b.get(k)!r}")
PY
  fi
  nvidia-smi --query-gpu=timestamp,memory.used,utilization.gpu --format=csv >"$dir/gpu-ready.csv"
  df -h "$OUT" >"$dir/disk-before.txt"

  PYTHONPATH="$ROOT/python" PYTHONNOUSERSITE=1 timeout -k 60 "$BENCH_TIMEOUT" "$VENV/bin/python" "$BENCH" \
    --num-clients "$clients" --num-rounds "$rounds" --request-length "$req_len" --output-length 256 \
    --distribution poisson --request-rate 8 --seed 42 --max-parallel 64 --disable-auto-run \
    --fixed-history-tokens --request-hash-log "$dir/hashes.jsonl" --ready-queue-policy fifo \
    --host 127.0.0.1 --port "$PORT" --model-path "$MODEL" --dataset-path "$DATASET" \
    --log-file "$dir/perf.jsonl" --tag "$cell" >"$dir/bench.log" 2>&1
  local bench_rc=$?
  printf 'bench_rc=%s end=%s\n' "$bench_rc" "$(date -Is)" >"$dir/bench-exit.txt"
  curl -fsS --max-time 20 "http://127.0.0.1:$PORT/metrics" >"$dir/metrics-at-bench-end.prom" || true
  if [[ "$bench_rc" != 0 ]]; then
    echo "BENCH_FAILED rc=$bench_rc" >"$dir/status.txt"; return 4
  fi
  "$VENV/bin/python" - "$dir/perf.jsonl" <<'PY' || { echo "BENCH_INCOMPLETE_OR_FAILED" >"$dir/status.txt"; return 4; }
import json, sys
row=json.loads(open(sys.argv[1]).read().strip().splitlines()[-1])
s=row["summary"]
assert s["completed_requests"] == s["total_requests"], s
assert s["failed_requests"] == 0, s
PY
  drain_cache "$dir" "$tier" || return 5
  curl -fsS --max-time 20 "http://127.0.0.1:$PORT/metrics" >"$dir/metrics-at-end.prom" || true
  df -h "$OUT" >"$dir/disk-after.txt"
  stop_service "$SERVER_PID" "$dir" || return 6
  grep -E 'Full KV Cache is allocated|SWA KV Cache is allocated|Allocating .* hierarchical KV host pool|ExtentFileBackend initialized|slots=.*max_size=' "$dir/server.log" >"$dir/pool-lines.txt" || true
  echo "DONE $(date -Is)" >"$dir/status.txt"
  printf 'cell=%s rc=0 summary=' "$cell" >>"$OUT/progress.txt"
  "$VENV/bin/python" - "$dir/perf.jsonl" >>"$OUT/progress.txt" 2>/dev/null <<'PY' || true
import json, sys
row=json.loads(open(sys.argv[1]).read().strip().splitlines()[-1])
print(json.dumps(row["summary"], sort_keys=True))
PY
}

if [[ "${M06_SMOKE:-0}" == "1" ]]; then printf 'MODE=SMOKE_NOT_ACCEPTANCE\n' >"$OUT/progress.txt"; else printf 'cells=c8-l1,c8-l2,c8-l3,long-l1,long-l2,long-l3\n' >"$OUT/progress.txt"; fi
if [[ -n "${M06_CELLS:-}" ]]; then
  read -r -a CELL_WORDS <<<"$M06_CELLS"
  CELL_SPECS=()
  for ((i=0; i<${#CELL_WORDS[@]}; i+=2)); do
    CELL_SPECS+=("${CELL_WORDS[i]} ${CELL_WORDS[i+1]}")
  done
else
  CELL_SPECS=("c8 l1" "c8 l2" "c8 l3" "long l1" "long l2" "long l3")
fi
for spec in "${CELL_SPECS[@]}"; do
  read -r workload tier <<<"$spec"
  printf 'BEGIN %s %s %s\n' "$workload" "$tier" "$(date -Is)" | tee -a "$OUT/progress.txt"
  run_cell "$workload" "$tier"
  printf 'END %s %s rc=0 %s\n' "$workload" "$tier" "$(date -Is)" | tee -a "$OUT/progress.txt"
done
printf 'DONE %s\n' "$(date -Is)" >"$OUT/status.txt"
