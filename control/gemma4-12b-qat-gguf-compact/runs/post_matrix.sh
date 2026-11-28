#!/usr/bin/env bash
# Post-matrix correctness artefacts: the FP32 oracle on the GPU and the Q4_0 ->
# Humming equivalence proof (both need the card; no service involved).
set -Eeuo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
RUNS=$HERE/../runs
GGUF=/data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf
PY=/home/ubuntu/venvs/sglang-3090/bin/python

exec 9>/tmp/f1-r16b-gpu-exclusive.lock
flock -n 9 || { echo GPU_LOCK_BUSY; exit 90; }

export PYTHONNOUSERSITE=1
export PYTHONPATH="/data/sglang-hicache/g2-quasar-runs/20261110T-g2-postrope-e5m2-quality/aot-sm86-package:/home/ubuntu/workspaces/3rdparty/sglang-hicache/python:/home/ubuntu/venvs/sglang-3090/lib/python3.12/site-packages:/home/ubuntu/workspaces/3rdparty/sglang-hicache/python/sglang/kernels/aot/python:/home/ubuntu/workspaces/3rdparty/sglang-hicache/control/gemma4-w4a16-3090-performance-capacity/runs/overlay"
export LD_LIBRARY_PATH="/home/ubuntu/venvs/sglang-3090/lib/python3.12/site-packages/torch/lib:/usr/local/cuda-12.9/lib64"
export SGLANG_CACHE_DIR=/data/sglang-hicache/gemma4-12b/cache HF_HOME=/data/sglang-hicache/gemma4-12b/cache/hf-home
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True

cd "$HERE"
echo "== oracle $(date -Is)"
"$PY" oracle_check.py "$GGUF" "$RUNS/oracle.json" > "$RUNS/oracle.log" 2>&1 || echo "oracle rc=$?" | tee -a "$RUNS/oracle.log"
grep -E "PASS|FAIL|max_rel|verdict" "$RUNS/oracle.log" | tail -20

echo "== humming equivalence $(date -Is)"
"$PY" q4_0_humming_equiv.py > "$RUNS/humming-equiv.log" 2>&1 || echo "equiv rc=$?"
tail -8 "$RUNS/humming-equiv.log"
echo POST_MATRIX_DONE
