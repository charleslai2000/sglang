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
FULL_TOKENS=${FULL_TOKENS:-65536}
HCSIZE=${HCSIZE:-2}
TARGET=${TARGET_TOKENS:-10306}
FILLER_TOKENS=${FILLER_TOKENS:-16384}
FILLER_COUNT=${FILLER_COUNT:-4}
WRITE_POLICY=${WRITE_POLICY:-write_through}
mkdir -p "$OUT/cell"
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
export SGLANG_GEMMA4_SWA_POOL_TOKENS=40960 SGLANG_FA2_RAGGED_EXTEND=0
export SGLANG_KERNEL_COMMON_OPS_PATH=/home/ubuntu/workspaces/3rdparty/.s3-build/sgl-kernel-v1m02-sm86-gguf/sm86/common_ops.so
cat >"$OUT/intent.txt" <<EOF
start=$(date -Is)
head=$(git -C "$ROOT" rev-parse HEAD)
script_sha256=$(sha256sum "$0" | awk '{print $1}')
port=$PORT
model=$GGUF
compute=official-gguf+humming+fused-q6k+fp8_e5m2+cta2+decode-graph+chunk2048
full_device_requested=$FULL_TOKENS
swa_floor=$FLOOR
hicache_ratio=$HCSIZE
write_policy=$WRITE_POLICY
storage_backend=none
probe_tokens=$TARGET filler=$FILLER_TOKENS*$FILLER_COUNT
workload_timeout_s=3600 expected=l2.json+demotion+restore; cleanup=stop server process group and verify port/gpu/lock
previous_attempt=l2-baseline-20261210T040000Z failed during probe import before client requests; fixed local import path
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
 --skip-server-warmup --enable-hierarchical-cache --hicache-write-policy "$WRITE_POLICY" \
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
LOG="$OUT/cell/server.log"
FULL_ACTUAL=$(grep 'Use sliding window memory pool' "$LOG" | tail -1 | sed -n 's/.*full_layer_tokens=\([0-9]*\).*/\1/p')
SWA_ACTUAL=$(grep 'Use sliding window memory pool' "$LOG" | tail -1 | sed -n 's/.*swa_layer_tokens=\([0-9]*\).*/\1/p')
printf 'full_actual=%s\nswa_actual=%s\n' "$FULL_ACTUAL" "$SWA_ACTUAL" >"$OUT/device-pool.txt"
if [[ ! $FULL_ACTUAL =~ ^[0-9]+$ || ! $SWA_ACTUAL =~ ^[0-9]+$ || $FULL_ACTUAL -ge $((TARGET+FILLER_TOKENS*FILLER_COUNT)) ]]; then echo "POOL_OR_PRESSURE_GUARD_FAILED full=$FULL_ACTUAL swa=$SWA_ACTUAL" >"$OUT/status.txt"; exit 2; fi
if ! grep -q '"hicache_storage_backend":null' "$OUT/cell/server-info.json" && ! grep -q '"hicache_storage_backend": null' "$OUT/cell/server-info.json"; then echo L3_BACKEND_NOT_NULL >"$OUT/status.txt"; exit 3; fi
printf 'device_pressure_ok=1\nworkload_tokens=%s\n' "$((TARGET+FILLER_TOKENS*FILLER_COUNT))" >>"$OUT/device-pool.txt"
export L2_TARGET_TOKENS="$TARGET" L2_FILLER_TOKENS="$FILLER_TOKENS" L2_FILLER_COUNT="$FILLER_COUNT" L2_SUFFIXES="${L2_SUFFIXES:-1,2,4,8,64}" T013_SERVER_LOG="$LOG" T013_SERVED_CONTEXT=32768
export PYTHONPATH="$ROOT/python:$AOT:$RUNS" PYTHONNOUSERSITE=1
/usr/bin/timeout --signal=TERM --kill-after=30s 2400s "$VENV/bin/python" "$RUNS/l2_probe.py" "$PORT" "$OUT/l2.json" >"$OUT/l2.log" 2>&1 || { echo L2_PROBE_FAILED >"$OUT/status.txt"; exit 4; }
cp "$OUT/l2.json" "$OUT/l2-probe-raw.json"
echo DONE >"$OUT/status.txt"
kill -TERM -- -"$PID" 2>/dev/null || true
wait "$PID" 2>/dev/null || true
PID=
rm -f "$OUT/cell/hold"
