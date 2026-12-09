#!/usr/bin/env bash
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-1.0
VENV=/home/ubuntu/venvs/sglang-v1.0-m02
MODEL=/data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf
LOCK=/tmp/f1-r16b-gpu-exclusive.lock
OUT=${OUT:-$ROOT/control/sglang-1.0-gemma4-12b-l1-migration/runs/q6k-dispatch-$(date -u +%Y%m%dT%H%M%SZ)}
mkdir -p "$OUT"
exec 9>"$LOCK"; flock -n 9 || { echo "GPU_LOCK_BUSY $LOCK" >&2; exit 75; }
PORT=${PORT:-30581}
if ss -ltnp | grep -q ":$PORT\\b"; then echo "PORT_BUSY $PORT" >&2; exit 91; fi
printf 'start=%s\nhead=%s\nmodel=%s\nport=%s\n' "$(date -Is)" "$(git -C "$ROOT" rev-parse HEAD)" "$MODEL" "$PORT" >"$OUT/intent.txt"
printf 'gpu_before=%s\n' "$(nvidia-smi --query-gpu=memory.used,utilization.gpu --format=csv,noheader | tr '\n' ';')" >>"$OUT/intent.txt"
export PYTHONNOUSERSITE=1
export PYTHONPATH="$ROOT/python/sglang/kernels/aot/python:$ROOT/python"
CUDA=/home/ubuntu/venvs/sglang-v1.0-m02/lib/python3.12/site-packages/nvidia/cu13
export LD_LIBRARY_PATH="/home/ubuntu/venvs/sglang-v1.0-m02/lib/python3.12/site-packages/tvm_ffi/lib:/home/ubuntu/venvs/sglang-v1.0-m02/lib/python3.12/site-packages/torch/lib:$CUDA/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export SGLANG_KERNEL_COMMON_OPS_PATH=/home/ubuntu/workspaces/3rdparty/.s3-build/sgl-kernel-v1m02-sm86-gguf/sm86/common_ops.so
export SGLANG_GGUF_FUSED_Q6K_HEAD=1
export SGLANG_CACHE_DIR=/data/sglang-hicache/gemma4-12b/cache
export TILELANG_CACHE_DIR=/data/sglang-hicache/gemma4-12b/cache/tilelang-m02
export GGUF_NUM_THREADS=1
/usr/bin/timeout --signal=TERM --kill-after=20s 900s "$VENV/bin/python" -u "$ROOT/control/sglang-1.0-gemma4-12b-l1-migration/runs/check-q6k-dispatch.py" "$OUT/result.json" >"$OUT/run.log" 2>&1
printf 'exit=0\nend=%s\ngpu_after=%s\n' "$(date -Is)" "$(nvidia-smi --query-gpu=memory.used,utilization.gpu --format=csv,noheader | tr '\n' ';')" >>"$OUT/intent.txt"
