#!/usr/bin/env bash
# Run the full-model A/B client against one arm of the 12B service.
#
#   t017_ab_cell.sh <out-dir> <arm: native|humming> [extra server args...]
#
# Production serving shape: Full/SWA pools at target, FP8 E5M2 KV, decode CUDA
# graph b32 (the graph path has to be exercised by the comparison, not bypassed).
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-hicache
RUNS=$ROOT/control/gemma4-12b-qat-gguf-compact/runs
OUT=${1:?usage: t017_ab_cell.sh <out-dir> <native|humming> [args...]}
ARM=${2:?arm}
shift 2
PORT=${PORT:-31511}
mkdir -p "$OUT"
rm -rf "$OUT/cell"; rm -f "$OUT/hold"

EXTRA_ENV=()
case "$ARM" in
  humming)     HUMMING=1 ;;
  humming-f16) HUMMING=1; EXTRA_ENV+=(SGLANG_HUMMING_USE_F16_ACCUM=1) ;;
  native)      HUMMING=0 ;;
  *) echo "unknown arm $ARM" >&2; exit 2 ;;
esac

env "${EXTRA_ENV[@]}" RUN12B_HOLD_FILE=$OUT/hold SGLANG_GGUF_HUMMING=$HUMMING SGLANG_GEMMA4_SWA_POOL_TOKENS=40960 \
  bash "$RUNS/run_12b.sh" "$OUT/cell" \
    --context-length 32768 --max-running-requests 32 --mem-fraction-static .96 \
    --max-total-tokens 1146880 --kv-cache-dtype fp8_e5m2 --attention-backend triton \
    --cuda-graph-backend-decode full --cuda-graph-max-bs-decode 32 \
    --disable-prefill-cuda-graph --chunked-prefill-size 2048 \
    "$@" > "$OUT/wrapper.log" 2>&1 &
WRAP=$!

for _ in $(seq 1 600); do
  grep -q '^READY' "$OUT/cell/status.txt" 2>/dev/null && break
  kill -0 "$WRAP" 2>/dev/null || { echo "wrapper exited early" >&2; break; }
  sleep 2
done
grep -q '^READY' "$OUT/cell/status.txt" || { echo "NOT_READY $ARM" >&2; touch "$OUT/hold"; wait $WRAP || true; exit 1; }

PYTHONNOUSERSITE=1 /home/ubuntu/venvs/sglang-3090/bin/python \
  "$RUNS/t017_ab_client.py" "$PORT" "$OUT/$ARM.json" "$ARM" > "$OUT/$ARM.log" 2>&1 || echo "CLIENT_FAILED" >&2

grep -E "KV Cache is allocated. dtype|max_total_num_tokens=|Capture target decode CUDA graph end" \
  "$OUT/cell/server.log" | sed 's/^\[[^]]*\] //' > "$OUT/pools.txt" || true
grep -cE "GGUF->Humming" "$OUT/cell/server.log" > "$OUT/humming-log-lines.txt" 2>/dev/null || true
touch "$OUT/hold"
wait $WRAP || true
echo "ARM_DONE $ARM"
