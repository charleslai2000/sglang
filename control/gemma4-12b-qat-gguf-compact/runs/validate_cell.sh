#!/usr/bin/env bash
# Run one validation cell of the 12B service.
#
#   validate_cell.sh <out-dir> <actions> [extra server args...]
#
# The GPU lock, argv snapshot, pool sizes and probe results all land in <out-dir>.
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-hicache
OUT=${1:?usage: validate_cell.sh <out-dir> <actions> [args...]}
ACTIONS=${2:?actions}
shift 2
PORT=${PORT:-31501}
mkdir -p "$OUT"
HOLD=$OUT/hold
rm -f "$HOLD" "$OUT/client.json"
# A stale status.txt from an earlier cell would fake readiness.
rm -rf "$OUT/cell"

RUN12B_HOLD_FILE=$HOLD bash "$ROOT/control/gemma4-12b-qat-gguf-compact/runs/run_12b.sh" \
  "$OUT/cell" "$@" > "$OUT/wrapper.log" 2>&1 &
WRAP=$!
trap 'touch "$HOLD" 2>/dev/null || true' EXIT

for _ in $(seq 1 500); do
  grep -q '^READY' "$OUT/cell/status.txt" 2>/dev/null && break
  kill -0 "$WRAP" 2>/dev/null || { echo "wrapper exited early"; break; }
  sleep 2
done

if grep -q '^READY' "$OUT/cell/status.txt" 2>/dev/null; then
  PYTHONNOUSERSITE=1 /home/ubuntu/venvs/sglang-3090/bin/python \
    "$ROOT/control/gemma4-12b-qat-gguf-compact/runs/t016_client.py" \
    "$PORT" "$OUT/client.json" "$ACTIONS" || echo CLIENT_FAILED | tee -a "$OUT/status.txt"
  nvidia-smi --query-gpu=memory.used,utilization.gpu --format=csv,noheader > "$OUT/gpu-after.csv"
else
  echo "READY_FAILED" > "$OUT/status.txt"
fi

touch "$HOLD"
wait $WRAP || true
grep -E "KV Cache is allocated. dtype|max_total_num_tokens=|Capture target decode CUDA graph end" \
  "$OUT/cell/server.log" | sed 's/^\[[^]]*\] //' > "$OUT/pools.txt" 2>/dev/null || true
cat "$OUT/pools.txt" 2>/dev/null
echo "CELL_DONE"
