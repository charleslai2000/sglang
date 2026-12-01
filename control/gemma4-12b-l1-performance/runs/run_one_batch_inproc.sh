#!/usr/bin/env bash
# T020 — official in-process `bench_one_batch` (no server), L1-only.
#
#   run_one_batch_inproc.sh <input_len> <output_len> <tag>
#
# The harness builds ONE Extend over the whole batch prompt, so its reachable
# envelope is bounded by activation memory: 32 x 30K tokens needs 15.7 GB for the
# gate_up output alone. This script exists to produce the in-process number where
# it is possible and to record the limit where it is not, so the server-backed
# cell is a documented substitution rather than an assumption.
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-hicache
VENV=/home/ubuntu/venvs/sglang-3090
AOT=/data/sglang-hicache/g2-quasar-runs/20261110T-g2-postrope-e5m2-quality/aot-sm86-package
MODEL=/data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf
TOK=/data/sglang-hicache/gemma4-12b/model
DATA=/data/sglang-hicache/gemma4-12b/runs/t020
LOCK=/tmp/f1-r16b-gpu-exclusive.lock

LEN=${1:?input_len}
OUTLEN=${2:?output_len}
TAG=${3:?tag}
BS=${BS:-32}
OUT=$DATA/$TAG
BUDGET=${BUDGET:-1800}

# Full pool must cover bs x (input+output) for the harness's own batch-size gate.
FULL=$(( BS * (LEN + OUTLEN) + 8192 ))
FULL=$(( (FULL + 255) / 256 * 256 ))
case "$LEN" in
  1024)  SWA=40960;  CHUNK=512  ;;
  8192)  SWA=51200;  CHUNK=512  ;;
  16384) SWA=51200;  CHUNK=512  ;;
  30000) SWA=45056;  CHUNK=256  ;;
  *)     SWA=40960;  CHUNK=512  ;;
esac

rm -rf "$OUT"; mkdir -p "$OUT"
exec 9>"$LOCK"
flock -n 9 || { echo GPU_LOCK_BUSY | tee "$OUT/status.txt"; exit 90; }

export PYTHONNOUSERSITE=1
export PYTHONPATH="$AOT:$ROOT/python:$VENV/lib/python3.12/site-packages:$ROOT/python/sglang/kernels/aot/python"
export LD_LIBRARY_PATH="$VENV/lib/python3.12/site-packages/torch/lib:/usr/local/cuda-12.9/lib64"
export SGLANG_CACHE_DIR=/data/sglang-hicache/gemma4-12b/cache
export HF_HOME=/data/sglang-hicache/gemma4-12b/cache/hf-home
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
export SGLANG_GGUF_HUMMING=1
export SGLANG_FA2_RAGGED_EXTEND=1
export SGLANG_T011_BF16_PREFIX_BUDGET_MB=128
export SGLANG_GEMMA4_SWA_POOL_TOKENS="$SWA"

printf 'in_process bench_one_batch batch=%s input=%s output=%s full=%s swa=%s chunk=%s\n' \
  "$BS" "$LEN" "$OUTLEN" "$FULL" "$SWA" "$CHUNK" > "$OUT/manifest.txt"
printf 'git_head=%s started=%s\n' "$(git -C "$ROOT" rev-parse HEAD)" "$(date -u +%FT%TZ)" >> "$OUT/manifest.txt"

gpu_cleanup(){ nvidia-smi --query-gpu=memory.used --format=csv,noheader > "$OUT/gpu-after.csv" 2>&1 || true; }
trap gpu_cleanup EXIT

set +e
( cd "$ROOT" && exec timeout -k 30 "$BUDGET" "$VENV/bin/python" -m sglang.benchmark.one_batch \
    --model-path "$MODEL" --tokenizer-path "$TOK" --trust-remote-code \
    --context-length 32768 --max-running-requests "$BS" \
    --max-total-tokens "$FULL" --mem-fraction-static 0.94 \
    --kv-cache-dtype fp8_e5m2 --attention-backend triton \
    --cuda-graph-backend-decode full --cuda-graph-max-bs-decode "$BS" \
    --disable-prefill-cuda-graph --chunked-prefill-size "$CHUNK" \
    --batch-size "$BS" --input-len "$LEN" --output-len "$OUTLEN" \
    --run-name "$TAG" --result-filename "$OUT/one-batch-inproc.jsonl" ) \
  > "$OUT/client.log" 2>&1
RC=$?
set -e
printf 'exit=%s done=%s\n' "$RC" "$(date -u +%FT%TZ)" >> "$OUT/status.txt"
exit "$RC"
