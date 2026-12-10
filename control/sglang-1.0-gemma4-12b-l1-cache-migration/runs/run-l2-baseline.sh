#!/usr/bin/env bash
# Frozen M02 L1 compute plus native L2 Host cache; explicitly no L3 backend.
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-1.0
RUNS=$ROOT/control/sglang-1.0-gemma4-12b-l1-cache-migration/runs
VENV=/home/ubuntu/venvs/sglang-v1.0-m02
MODEL=/data/sglang-hicache/gemma4-12b/model
GGUF=$MODEL/gemma-4-12b-it-qat-q4_0.gguf
AOT=$ROOT/python/sglang/kernels/aot/python
LOCK=/tmp/f1-r16b-gpu-exclusive.lock
OUT=${1:?usage: run-l2-baseline.sh <output-dir>}
PORT=${PORT:-30596}
FLOOR=${FLOOR:-40960}
SWA_TOKENS=${SWA_TOKENS:-$FLOOR}
FULL_TOKENS=${FULL_TOKENS:-16384}
HCSIZE=${HCSIZE:-2}
TARGET=${TARGET_TOKENS:-10306}
FILLER_TOKENS=${FILLER_TOKENS:-16384}
FILLER_COUNT=${FILLER_COUNT:-4}
GENERATED_TOKENS=${GENERATED_TOKENS:-1}
WRITE_POLICY=${WRITE_POLICY:-write_through}
mkdir -p "$OUT/cell"
EXPECTED_FILLER_COUNT=${EXPECTED_FILLER_COUNT:-$FILLER_COUNT}
if [[ "$FULL_TOKENS" != 16384 || "$SWA_TOKENS" != 12288 || "$HCSIZE" != 2 || "$TARGET" != 4096 || "$FILLER_TOKENS" != 4096 || "$FILLER_COUNT" != "$EXPECTED_FILLER_COUNT" ]]; then echo "DIAGNOSTIC_CONFIG_MISMATCH full_requested=$FULL_TOKENS swa_requested=$SWA_TOKENS ratio=$HCSIZE target=$TARGET fillers=${FILLER_COUNT}x${FILLER_TOKENS} expected_filler_count=$EXPECTED_FILLER_COUNT" >"$OUT/status.txt"; exit 5; fi
exec 9>"$LOCK"
flock -n 9 || { echo GPU_LOCK_BUSY >"$OUT/status.txt"; exit 90; }
ss -ltn | grep -q ":$PORT\\b" && { echo "PORT_BUSY $PORT" >"$OUT/status.txt"; exit 91; } || true
export PYTHONNOUSERSITE=1 PYTHONPATH="$AOT:$ROOT/python"
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
CUDA=$VENV/lib/python3.12/site-packages/nvidia/cu13
export LD_LIBRARY_PATH="$VENV/lib/python3.12/site-packages/tvm_ffi/lib:$VENV/lib/python3.12/site-packages/torch/lib:$CUDA/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export SGLANG_CACHE_DIR=/data/sglang-hicache/gemma4-12b/cache HF_HOME=/data/sglang-hicache/gemma4-12b/cache/hf-home
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_DATASETS_OFFLINE=1
export SGLANG_GGUF_HUMMING=1 SGLANG_GGUF_FUSED_Q6K_HEAD=1 SGLANG_HUMMING_DECODE_TUNING=cta2
export SGLANG_GEMMA4_SWA_POOL_TOKENS="$SWA_TOKENS" SGLANG_FA2_RAGGED_EXTEND=0
export SGLANG_KERNEL_COMMON_OPS_PATH=/home/ubuntu/workspaces/3rdparty/.s3-build/sgl-kernel-v1m02-sm86-gguf/sm86/common_ops.so
cat >"$OUT/intent.txt" <<EOF
start=$(date -Is)
head=$(git -C "$ROOT" rev-parse HEAD)
script_sha256=$(sha256sum "$0" | awk '{print $1}')
port=$PORT
model=$GGUF
compute=official-gguf+humming+fused-q6k+fp8_e5m2+cta2+decode-graph+chunk2048
full_device_requested=$FULL_TOKENS
swa_tokens=$SWA_TOKENS (temporary diagnostic override only; production remains 40960)
hicache_ratio=$HCSIZE
write_policy=$WRITE_POLICY
storage_backend=none
probe_tokens=$TARGET filler=$FILLER_TOKENS*$FILLER_COUNT
workload_timeout_s=3600 expected=l2.json+demotion+restore; cleanup=stop server process group and verify port/gpu/lock
diagnostic_config=Full=$FULL_TOKENS SWA=$SWA_TOKENS hicache_ratio=$HCSIZE target=$TARGET filler=${FILLER_COUNT}x${FILLER_TOKENS}; frozen production values unchanged
EOF
printf '%q ' "$VENV/bin/python" -m sglang.launch_server --model-path "$GGUF" --tokenizer-path "$MODEL" --host 127.0.0.1 --port "$PORT" --tp-size 1 --kv-cache-dtype fp8_e5m2 --mem-fraction-static .96 --max-total-tokens "$FULL_TOKENS" --context-length 32768 --max-running-requests 8 --swa-full-tokens-ratio .8 --cuda-graph-backend-decode full --cuda-graph-max-bs-decode 32 --disable-prefill-cuda-graph --chunked-prefill-size 2048 --enable-hierarchical-cache --hicache-write-policy "$WRITE_POLICY" --hicache-io-backend kernel --hicache-mem-layout page_first --hicache-host-memory-mode cache --hicache-ratio "$HCSIZE" >"$OUT/cell/command.txt"
PID=
cleanup(){ local rc=$?; trap - EXIT INT TERM; set +e; if [[ -n $PID ]]; then kill -TERM -- -"$PID" 2>/dev/null; wait "$PID" 2>/dev/null; fi; ss -ltnp | grep ":$PORT\\b" >"$OUT/port-after.txt" 2>&1 || true; nvidia-smi --query-gpu=memory.used,utilization.gpu --format=csv,noheader >"$OUT/gpu-after.txt"; echo "end=$(date -Is) exit=$rc" >>"$OUT/intent.txt"; }; trap cleanup EXIT INT TERM
mkdir -p "$OUT/cell"; rm -f "$OUT/cell/hold"; touch "$OUT/cell/hold"
setsid /usr/bin/timeout --signal=TERM --kill-after=45s 3600s "$VENV/bin/python" -m sglang.launch_server \
 --model-path "$GGUF" --tokenizer-path "$MODEL" --served-model-name gemma4-12b \
 --host 127.0.0.1 --port "$PORT" --tp-size 1 --device cuda \
 --kv-cache-dtype fp8_e5m2 --attention-backend triton --mem-fraction-static .96 \
 --max-total-tokens "$FULL_TOKENS" --context-length 32768 --max-running-requests 8 \
 --swa-full-tokens-ratio .8 --cuda-graph-backend-decode full --cuda-graph-max-bs-decode 32 \
 --disable-prefill-cuda-graph --chunked-prefill-size 2048 --trust-remote-code --load-format gguf \
 --skip-server-warmup --enable-metrics --enable-hierarchical-cache --hicache-write-policy "$WRITE_POLICY" \
 --hicache-io-backend kernel --hicache-mem-layout page_first --hicache-host-memory-mode cache \
 --hicache-ratio "$HCSIZE" >"$OUT/cell/server.log" 2>&1 &
PID=$!; echo "server_wrapper_pid=$PID" >>"$OUT/intent.txt"
ready=0
for _ in $(seq 1 900); do
 if curl -fsS --max-time 2 "http://127.0.0.1:$PORT/health" >"$OUT/cell/health.json" 2>/dev/null; then ready=1; break; fi
 kill -0 "$PID" 2>/dev/null || break; sleep 1
done
if (( ! ready )); then echo READY_FAILED >"$OUT/status.txt"; exit 1; fi
curl -fsS "http://127.0.0.1:$PORT/server_info" >"$OUT/cell/server-info.json"
curl -fsS "http://127.0.0.1:$PORT/metrics" >"$OUT/cell/metrics-before.prom" || true
LOG="$OUT/cell/server.log"
awk '/MemTotal:|MemAvailable:|Shmem:|Mlocked:/{print}' /proc/meminfo >"$OUT/host-memory-before.txt"
FULL_ACTUAL=$(grep 'Use sliding window memory pool' "$LOG" | tail -1 | sed -n 's/.*full_layer_tokens=\([0-9]*\).*/\1/p')
SWA_ACTUAL=$(grep 'Use sliding window memory pool' "$LOG" | tail -1 | sed -n 's/.*swa_layer_tokens=\([0-9]*\).*/\1/p')
HOST_FULL=$(grep -E 'Allocating full hierarchical KV host pool:' "$LOG" | tail -1 | sed -n 's/.*pool: \([0-9]*\) tokens.*/\1/p')
HOST_SWA=$(grep -E 'Allocating swa hierarchical KV host pool:' "$LOG" | tail -1 | sed -n 's/.*pool: \([0-9]*\) tokens.*/\1/p')
WORKSET=$((TARGET+GENERATED_TOKENS+FILLER_COUNT*(FILLER_TOKENS+GENERATED_TOKENS)))
printf 'full_device_actual=%s\nswa_device_actual=%s\nfull_host_actual=%s\nswa_host_actual=%s\nworkset_tokens_including_generation=%s\n' "$FULL_ACTUAL" "$SWA_ACTUAL" "$HOST_FULL" "$HOST_SWA" "$WORKSET" >"$OUT/device-pool.txt"
if [[ ! $FULL_ACTUAL =~ ^[0-9]+$ || ! $SWA_ACTUAL =~ ^[0-9]+$ || ! $HOST_FULL =~ ^[0-9]+$ || ! $HOST_SWA =~ ^[0-9]+$ || $WORKSET -ge $HOST_FULL || $WORKSET -ge $HOST_SWA ]]; then echo "POOL_OR_WORKSET_GUARD_FAILED full_device=$FULL_ACTUAL swa_device=$SWA_ACTUAL full_host=$HOST_FULL swa_host=$HOST_SWA workset=$WORKSET" >"$OUT/status.txt"; exit 2; fi
awk '/MemTotal:|MemAvailable:|Shmem:|Mlocked:/{print}' /proc/meminfo >"$OUT/host-memory-after-alloc.txt"
if ! grep -q '"hicache_storage_backend":null' "$OUT/cell/server-info.json" && ! grep -q '"hicache_storage_backend": null' "$OUT/cell/server-info.json"; then echo L3_BACKEND_NOT_NULL >"$OUT/status.txt"; exit 3; fi
printf 'host_workset_ok=1\n' >>"$OUT/device-pool.txt"
export L2_TARGET_TOKENS="$TARGET" L2_FILLER_TOKENS="$FILLER_TOKENS" L2_FILLER_COUNT="$FILLER_COUNT" L2_GENERATED_TOKENS="$GENERATED_TOKENS" L2_SUFFIXES="${L2_SUFFIXES:-1,2,4,8,64}" T013_SERVER_LOG="$LOG" T013_SERVED_CONTEXT=32768
export PYTHONPATH="$ROOT/python:$AOT:$RUNS" PYTHONNOUSERSITE=1
/usr/bin/timeout --signal=TERM --kill-after=30s 2400s "$VENV/bin/python" "$RUNS/l2_probe.py" "$PORT" "$OUT/l2.json" >"$OUT/l2.log" 2>&1 || { echo L2_PROBE_FAILED >"$OUT/status.txt"; exit 4; }
cp "$OUT/l2.json" "$OUT/l2-probe-raw.json"
curl -fsS "http://127.0.0.1:$PORT/metrics" >"$OUT/cell/metrics-after.prom" || true
"$VENV/bin/python" - "$OUT/cell/metrics-before.prom" "$OUT/cell/metrics-after.prom" "$OUT/cell/l2-counter-delta.json" <<'PY'
import json, re, sys

def parse(path):
    values = {}
    try:
        lines = open(path).read().splitlines()
    except OSError:
        return values
    for line in lines:
        match = re.match(r'^(sglang:(?:hicache_backup_bytes_total|load_back_bytes_total|hicache_backup_tokens_total|load_back_tokens_total))(?P<labels>\{[^}]*\})?\s+([0-9.eE+-]+)$', line)
        if match:
            values[(match.group(1), match.group('labels') or '')] = float(match.group(3))
    return values
before, after = parse(sys.argv[1]), parse(sys.argv[2])
keys = sorted(set(before) | set(after))
json.dump({f'{name}{labels}': after.get((name, labels), 0) - before.get((name, labels), 0) for name, labels in keys}, open(sys.argv[3], 'w'), indent=2)
PY
echo DONE >"$OUT/status.txt"
kill -TERM -- -"$PID" 2>/dev/null || true
wait "$PID" 2>/dev/null || true
PID=
rm -f "$OUT/cell/hold"
