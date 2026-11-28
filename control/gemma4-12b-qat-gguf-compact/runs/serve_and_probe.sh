#!/usr/bin/env bash
# Serve the 12B and drive the correctness probe against the live service.
#
#   serve_and_probe.sh <out-dir> [extra server args...]
#
# run_12b.sh holds the GPU lock and, with RUN12B_HOLD_FILE set, keeps the service
# up until this script drops the marker. Probe results land in <out-dir>/probe.json.
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-hicache
OUT=${1:?usage: serve_and_probe.sh <out-dir> [args...]}
shift
PORT=${PORT:-31501}
mkdir -p "$OUT"
HOLD=$OUT/hold
rm -f "$HOLD"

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
    "$ROOT/control/gemma4-12b-qat-gguf-compact/runs/probe_client.py" "$PORT" "$OUT/probe.json" \
    || echo PROBE_FAILED | tee -a "$OUT/status.txt"
fi

touch "$HOLD"
wait $WRAP || true
echo "SERVE_AND_PROBE_DONE"
