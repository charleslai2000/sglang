#!/usr/bin/env bash
# One bounded service, fresh c1 pass then flush + c1 L3-restore pass.
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-1.0
VENV=/home/ubuntu/venvs/sglang-v1.0-m02
MODEL=/data/sglang-hicache/gemma4-12b/model
GGUF=$MODEL/gemma-4-12b-it-qat-q4_0.gguf
AOT=$ROOT/python/sglang/kernels/aot/python
AUX=$ROOT/control/sglang-1.0-gemma4-12b-l3-extent-migration/runs/kvcacheio-aux/build/lib/sglang_kvcacheio_aux.so
AUX_PY=$ROOT/control/sglang-1.0-gemma4-12b-l3-extent-migration/runs/kvcacheio-aux/python
COMMON_OPS=/home/ubuntu/workspaces/3rdparty/.s3-build/sgl-kernel-v1m02-sm86-gguf/sm86/common_ops.so
CLIENT=$ROOT/control/sglang-1.0-gemma4-12b-l3-recovery-reliability/runs/m05-c1-matched.py
LOCK=/tmp/f1-r16b-gpu-exclusive.lock
PORT=${PORT:-31681}
OUT=${1:?usage: run-m05-c1-matched.sh <new-output-dir>}
SERVICE_TIMEOUT=${SERVICE_TIMEOUT:-1500}
MIN_FREE_KB=4194304
[[ ! -e "$OUT" ]] || { echo "OUTPUT_EXISTS $OUT" >&2; exit 94; }
[[ -r "$GGUF" && -r "$CLIENT" ]] || { echo INPUT_MISSING >&2; exit 96; }
[[ -r "$COMMON_OPS" && -r "$AUX" ]] || { echo KERNEL_ARTIFACT_MISSING >&2; exit 97; }
mkdir -p "$OUT/storage"
exec 9>"$LOCK"
flock -n 9 || { echo GPU_LOCK_BUSY >"$OUT/status.txt"; exit 90; }
ss -ltn | grep -q ":$PORT\b" && { echo PORT_BUSY >"$OUT/status.txt"; exit 91; }
ps -eo pid,args | grep -E 'sglang.launch_server|m05-c1-matched.py' | grep -v grep >"$OUT/preexisting.txt" || true
[[ ! -s "$OUT/preexisting.txt" ]] || { echo ACTIVE_WORKLOAD_FOUND >"$OUT/status.txt"; exit 93; }
GPU_MIB=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | head -1 | tr -d ' ')
[[ "$GPU_MIB" =~ ^[0-9]+$ ]] && (( GPU_MIB <= 128 )) || { echo "GPU_NOT_IDLE $GPU_MIB" >"$OUT/status.txt"; exit 92; }
FREE_KB=$(df -Pk "$OUT" | awk 'NR==2 {print $4}')
[[ "$FREE_KB" =~ ^[0-9]+$ ]] && (( FREE_KB >= MIN_FREE_KB )) || { echo STORAGE_FREE_LOW >"$OUT/status.txt"; exit 98; }
printf 'start=%s\nhead=%s\nbranch=%s\nport=%s\nfree_kb=%s\ngpu_mib=%s\n' \
 "$(date -Is)" "$(git -C "$ROOT" rev-parse HEAD)" "$(git -C "$ROOT" branch --show-current)" \
 "$PORT" "$FREE_KB" "$GPU_MIB" >"$OUT/intent.txt"

export PYTHONNOUSERSITE=1 PYTHONPATH="$AUX_PY:$AOT:$ROOT/python"
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
CUDA=$VENV/lib/python3.12/site-packages/nvidia/cu13
export LD_LIBRARY_PATH="$VENV/lib/python3.12/site-packages/tvm_ffi/lib:$VENV/lib/python3.12/site-packages/torch/lib:$CUDA/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export SGLANG_CACHE_DIR=/data/sglang-hicache/gemma4-12b/cache HF_HOME=/data/sglang-hicache/gemma4-12b/cache/hf-home
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_DATASETS_OFFLINE=1
export SGLANG_GGUF_HUMMING=1 SGLANG_GGUF_FUSED_Q6K_HEAD=1 SGLANG_HUMMING_DECODE_TUNING=cta2
export SGLANG_GEMMA4_SWA_POOL_TOKENS=40960 SGLANG_FA2_RAGGED_EXTEND=0
export SGLANG_UNIFIED_RADIX_TREE_CORE_BACKEND=rust SGLANG_RUST_BUILD_MODE=auto
export SGLANG_HICACHE_SKIP_HOST_DUPLICATE_RECLAIM=1
export SGLANG_L3_NATIVE_WRITE_PATH=0 SGLANG_KVCACHEIO_AUX_PATH="$AUX"
export SGLANG_KERNEL_COMMON_OPS_PATH="$COMMON_OPS"

SERVER_PID=
stop_service() {
  local pid=$1 dir=$2 rc=0
  set +e
  printf 'stop_requested=%s\ntarget=%s\n' "$(date -Is)" "$pid" >"$dir/stop.txt"
  kill -TERM -- -"$pid" 2>/dev/null || kill -TERM "$pid" 2>/dev/null
  for _ in $(seq 1 90); do
    kill -0 "$pid" 2>/dev/null || { rc=0; break; }
    [[ "$(ps -o stat= -p "$pid" 2>/dev/null | tr -d ' ')" == Z* ]] && { rc=0; break; }
    sleep 1
  done
  if kill -0 "$pid" 2>/dev/null; then
    kill -KILL -- -"$pid" 2>/dev/null || kill -KILL "$pid" 2>/dev/null
    rc=1
  fi
  wait "$pid" 2>/dev/null
  for _ in $(seq 1 30); do ss -ltn | grep -q ":$PORT\b" || break; sleep 1; done
  ss -ltnp | grep ":$PORT\b" >"$dir/port-after.txt" 2>&1 || true
  ps -eo pid,args | grep -F -- "--port $PORT" | grep -v grep >"$dir/processes-after.txt" || true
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
  if [[ -n "$SERVER_PID" ]]; then stop_service "$SERVER_PID" "$OUT" || crc=$?; fi
  nvidia-smi --query-gpu=timestamp,memory.used,utilization.gpu --format=csv >"$OUT/gpu-after.csv"
  flock -u 9
  printf 'end=%s exit=%s cleanup_exit=%s\n' "$(date -Is)" "$rc" "$crc" >>"$OUT/intent.txt"
  if (( rc == 0 && crc != 0 )); then rc=$crc; fi
  exit "$rc"
}
trap cleanup EXIT
trap 'exit 143' TERM
trap 'exit 130' INT

args=(
  --model-path "$GGUF" --tokenizer-path "$MODEL" --served-model-name gemma4-12b
  --host 127.0.0.1 --port "$PORT" --tp-size 1 --device cuda
  --kv-cache-dtype fp8_e5m2 --attention-backend triton --mem-fraction-static .96
  --max-total-tokens 1146880 --context-length 32768 --max-running-requests 32
  --swa-full-tokens-ratio .8 --cuda-graph-backend-decode full --cuda-graph-max-bs-decode 32
  --disable-prefill-cuda-graph --chunked-prefill-size 2048
  --trust-remote-code --load-format gguf --skip-server-warmup --enable-metrics --log-level info
  --enable-hierarchical-cache --hicache-write-policy write_through
  --hicache-io-backend direct --hicache-mem-layout page_first_direct
  --hicache-host-memory-mode cache
  --hicache-storage-backend fast_file --hicache-storage-key-scheme rank-suffix
  --hicache-storage-prefetch-policy wait_complete
  --hicache-storage-backend-extra-config "{\"file_storage_path\":\"$OUT/storage\",\"enable_metadata_cache\":false}"
)
setsid /usr/bin/timeout --signal=TERM --kill-after=45s "$SERVICE_TIMEOUT" \
  "$VENV/bin/python" -m sglang.launch_server "${args[@]}" >"$OUT/server.log" 2>&1 &
SERVER_PID=$!
printf 'server_group=%s started=%s\n' "$SERVER_PID" "$(date -Is)" >"$OUT/manifest.txt"
for _ in $(seq 1 900); do
  if curl -fsS --max-time 2 "http://127.0.0.1:$PORT/health_generate" >"$OUT/health.json" 2>/dev/null; then break; fi
  kill -0 "$SERVER_PID" 2>/dev/null || { tail -120 "$OUT/server.log" >"$OUT/server-tail.txt"; exit 2; }
  sleep 1
done
PYTHONPATH="$ROOT/python" PYTHONNOUSERSITE=1 "$VENV/bin/python" "$CLIENT" \
  --port "$PORT" --out "$OUT" >"$OUT/client.log" 2>&1
curl -fsS --max-time 30 "http://127.0.0.1:$PORT/metrics" >"$OUT/metrics-after.prom" 2>/dev/null || true
stop_service "$SERVER_PID" "$OUT"
printf 'DONE\n' >"$OUT/status.txt"
