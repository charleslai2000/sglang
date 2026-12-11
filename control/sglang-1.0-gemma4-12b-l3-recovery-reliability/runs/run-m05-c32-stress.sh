#!/usr/bin/env bash
# Bounded M05 c32 stress and fault recovery on a small FastFile namespace.
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-1.0
VENV=/home/ubuntu/venvs/sglang-v1.0-m02
MODEL=/data/sglang-hicache/gemma4-12b/model
GGUF=$MODEL/gemma-4-12b-it-qat-q4_0.gguf
AOT=$ROOT/python/sglang/kernels/aot/python
AUX=$ROOT/control/sglang-1.0-gemma4-12b-l3-extent-migration/runs/kvcacheio-aux/build/lib/sglang_kvcacheio_aux.so
AUX_PY=$ROOT/control/sglang-1.0-gemma4-12b-l3-extent-migration/runs/kvcacheio-aux/python
COMMON_OPS=/home/ubuntu/workspaces/3rdparty/.s3-build/sgl-kernel-v1m02-sm86-gguf/sm86/common_ops.so
CLIENT=$ROOT/control/sglang-1.0-gemma4-12b-l3-recovery-reliability/runs/m05-c32-stress.py
LOCK=/tmp/f1-r16b-gpu-exclusive.lock
PORT=${PORT:-31680}
OUT=${1:?usage: run-m05-c32-stress.sh <new-output-dir>}
WRAPPER_TIMEOUT=${WRAPPER_TIMEOUT:-2400}
SERVICE_TIMEOUT=${SERVICE_TIMEOUT:-1200}
CLIENT_TIMEOUT=${CLIENT_TIMEOUT:-600}
MIN_FREE_KB=${MIN_FREE_KB:-4194304}
[[ ! -e "$OUT" ]] || { echo "OUTPUT_EXISTS $OUT" >&2; exit 94; }
[[ -r "$GGUF" && -r "$MODEL/config.json" && -r "$CLIENT" ]] || { echo INPUT_MISSING >&2; exit 96; }
[[ -r "$COMMON_OPS" && -r "$AUX" ]] || { echo KERNEL_ARTIFACT_MISSING >&2; exit 97; }
mkdir -p "$OUT/storage" "$OUT/phases"
exec 9>"$LOCK"
flock -n 9 || { echo GPU_LOCK_BUSY >"$OUT/status.txt"; exit 90; }
ss -ltn | grep -q ":$PORT\b" && { echo "PORT_BUSY $PORT" >"$OUT/status.txt"; exit 91; }
ps -eo pid,ppid,pgid,stat,etime,args | grep -E 'sglang.launch_server|m05-c32-stress.py' | grep -v grep >"$OUT/preexisting.txt" || true
[[ ! -s "$OUT/preexisting.txt" ]] || { echo ACTIVE_WORKLOAD_FOUND >"$OUT/status.txt"; exit 93; }
GPU_MIB=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | head -1 | tr -d ' ')
[[ "$GPU_MIB" =~ ^[0-9]+$ ]] && (( GPU_MIB <= 128 )) || { echo "GPU_NOT_IDLE memory_mib=$GPU_MIB" >"$OUT/status.txt"; exit 92; }
FREE_KB=$(df -Pk "$OUT" | awk 'NR==2 {print $4}')
[[ "$FREE_KB" =~ ^[0-9]+$ ]] && (( FREE_KB >= MIN_FREE_KB )) || { echo "STORAGE_FREE_LOW available_kb=$FREE_KB" >"$OUT/status.txt"; exit 98; }
printf 'start=%s\nhead=%s\nbranch=%s\nport=%s\nwrapper=%s\nscript_sha256=%s\nfree_kb=%s\ngpu_mib=%s\n' \
  "$(date -Is)" "$(git -C "$ROOT" rev-parse HEAD)" "$(git -C "$ROOT" branch --show-current)" \
  "$PORT" "$$" "$(sha256sum "$0" | awk '{print $1}')" "$FREE_KB" "$GPU_MIB" >"$OUT/intent.txt"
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
CURRENT_DIR=$OUT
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
  if [[ -n "$SERVER_PID" ]]; then
    stop_service "$SERVER_PID" "${CURRENT_DIR:-$OUT}" || crc=$?
  fi
  nvidia-smi --query-gpu=timestamp,memory.used,utilization.gpu --format=csv >"$OUT/gpu-after.csv"
  flock -u 9
  printf 'end=%s exit=%s cleanup_exit=%s\n' "$(date -Is)" "$rc" "$crc" >>"$OUT/intent.txt"
  if (( rc == 0 && crc != 0 )); then rc=$crc; fi
  exit "$rc"
}
trap cleanup EXIT
trap 'exit 143' TERM
trap 'exit 130' INT

launch_phase() {
  local phase=$1 failure=$2 delay=$3
  local dir=$OUT/phases/$phase
  CURRENT_DIR=$dir
  mkdir -p "$dir"
  local args=(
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
  printf '%q ' env SGLANG_TEST_HICACHE_BACKEND_RANDOM_FAILURE="$failure" \
    SGLANG_TEST_HICACHE_BACKEND_RANDOM_DELAY="$delay" \
    "$VENV/bin/python" -m sglang.launch_server "${args[@]}" >"$dir/launch.txt"; echo >>"$dir/launch.txt"
  env SGLANG_TEST_HICACHE_BACKEND_RANDOM_FAILURE="$failure" \
    SGLANG_TEST_HICACHE_BACKEND_RANDOM_DELAY="$delay" \
    setsid /usr/bin/timeout --signal=TERM --kill-after=45s "$SERVICE_TIMEOUT" \
    "$VENV/bin/python" -m sglang.launch_server "${args[@]}" >"$dir/server.log" 2>&1 &
  SERVER_PID=$!
  printf 'server_group=%s failure=%s delay=%s started=%s\n' "$SERVER_PID" "$failure" "$delay" "$(date -Is)" >"$dir/manifest.txt"
  for _ in $(seq 1 900); do
    if curl -fsS --max-time 2 "http://127.0.0.1:$PORT/health_generate" >"$dir/health.json" 2>/dev/null; then
      return 0
    fi
    kill -0 "$SERVER_PID" 2>/dev/null || break
    sleep 1
  done
  tail -120 "$dir/server.log" >"$dir/server-tail.txt"
  return 2
}

run_phase() {
  local phase=$1 first=$2 rounds=$3 flush=$4
  local dir=$OUT/phases/$phase
  CURRENT_DIR=$dir
  PYTHONPATH="$ROOT/python" PYTHONNOUSERSITE=1 "$VENV/bin/python" "$CLIENT" \
    --port "$PORT" --out "$dir" --phase "$phase" \
    --first-round "$first" --rounds "$rounds" $flush \
    >"$dir/client.log" 2>&1
  local rc=$?
  curl -fsS --max-time 30 "http://127.0.0.1:$PORT/metrics" >"$dir/metrics-after.prom" 2>/dev/null || true
  return "$rc"
}

# Phase 1: prime + two L3-after-flush rounds on a clean namespace.
launch_phase normal1 0 0
run_phase normal1 1 3 ""
stop_service "$SERVER_PID" "$OUT/phases/normal1"

# Phase 2: restart on the same namespace, inject backend failures/delay.
launch_phase fault 0.05 0.05
run_phase fault 4 2 "--flush-before-each"
stop_service "$SERVER_PID" "$OUT/phases/fault"

# Phase 3: restart without faults; recovery must return to baseline behavior.
launch_phase normal2 0 0
run_phase normal2 6 2 "--flush-before-each"
stop_service "$SERVER_PID" "$OUT/phases/normal2"

PYTHONPATH="$ROOT/python" "$VENV/bin/python" - "$OUT" <<'PY'
import json, sys
from pathlib import Path
out=Path(sys.argv[1])
phases={}
for name in ("normal1","fault","normal2"):
    p=out/"phases"/name/(name+"-summary.json")
    phases[name]=json.load(open(p))
rounds=[r for s in phases.values() for r in s["rounds"]]
fail=[r for r in rounds if r["errors"] or not r["outputs_stable"]]
last=rounds[-1] if rounds else None
verdict={
    "functional_pass": not fail and last is not None,
    "round_count": len(rounds),
    "failed_rounds": [r["round"] for r in fail],
    "phases": phases,
    "final_round": last,
    "fault_rounds": [r for r in rounds if "fault" in r["phase"]],
}
(out/"stress-verdict.json").write_text(json.dumps(verdict,indent=2)+"\n")
print(json.dumps({k:v for k,v in verdict.items() if k not in ("phases",)},indent=2))
raise SystemExit(0 if verdict["functional_pass"] else 2)
PY
printf 'storage_free_kb_after=%s\n' "$(df -Pk "$OUT" | awk 'NR==2 {print $4}')" >>"$OUT/intent.txt"
printf 'DONE\n' >"$OUT/status.txt"
