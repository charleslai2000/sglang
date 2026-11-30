#!/usr/bin/env bash
# T019.2 L2 (Host->Device) restore check: one service, NO L3 backend.
#
#   run-l2.sh <out-dir>
#
# The device Full pool is deliberately smaller than the workload (two 16,384-
# token fillers after a 10,306-token target), so the target's finished prefix is
# demoted to the Host pool; the second scored pass can then only be served by a
# Host->Device load.  With no storage backend configured this cell cannot be
# confused with L3.
#
# SWA pool floor is a parameter so the same cell can be run twice:
#   FLOOR=40960 (>= Full device pool) keeps the SWA window device-resident and
#                 isolates the Full Host->Device path.
#   FLOOR=4096  also demotes SWA windows, exercising the SWA Host->Device path.
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-hicache
RUNS=$ROOT/control/gemma4-12b-qat-gguf-compact/runs
OUT=${1:?usage: run-l2.sh <durable-output-dir>}
PORT=${PORT:-31521}
FLOOR=${FLOOR:-40960}
FULL_TOKENS=${FULL_TOKENS:-32768}
HCSIZE=${HCSIZE:-8}
TARGET=${TARGET_TOKENS:-10306}
FILLER_TOKENS=${FILLER_TOKENS:-24576}
FILLER_COUNT=${FILLER_COUNT:-3}
WRITE_POLICY=${WRITE_POLICY:-write_through}
PYTHON=/home/ubuntu/venvs/sglang-3090/bin/python
AOT=/data/sglang-hicache/g2-quasar-runs/20261110T-g2-postrope-e5m2-quality/aot-sm86-package
mkdir -p "$OUT"
export PORT FLOOR HCSIZE TARGET

printf 'start=%s\nout=%s\nport=%s\nfull_device_tokens=%s\nswa_floor=%s\nhicache_gb=%s\ntarget_tokens=%s\nfiller_tokens=%s\nfiller_count=%s\nstorage_backend=none(off)\ngguf_humming=%s\n' \
  "$(date -Is)" "$OUT" "$PORT" "$FULL_TOKENS" "$FLOOR" "$HCSIZE" "$TARGET" "$FILLER_TOKENS" \
  "$FILLER_COUNT" "${SGLANG_GGUF_HUMMING:-0}" >"$OUT/intent.txt"
printf 'l2_suffixes=%s\nwrite_policy=%s\n' "${L2_SUFFIXES:-}" "$WRITE_POLICY" >>"$OUT/intent.txt"
{
  printf 'source_head=%s\n' "$(git -C "$ROOT" rev-parse HEAD)"
  git -C "$ROOT" status --short
  printf 'script_sha256=%s\n' "$(sha256sum "$0" | awk '{print $1}')"
} >>"$OUT/intent.txt"

WRAP=
HOLD_FILE=
cleanup() {
  local rc=$?
  trap - EXIT INT TERM
  if [[ -n $WRAP ]]; then
    [[ -z $HOLD_FILE ]] || touch "$HOLD_FILE"
    wait "$WRAP" || true
  fi
  exit "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

mkdir -p "$OUT/cell"
rm -f "$OUT/cell/hold"
HOLD_FILE="$OUT/cell/hold"
# No --hicache-storage-backend: L2 only.
env SGLANG_GEMMA4_SWA_POOL_TOKENS="$FLOOR" \
    SGLANG_GGUF_HUMMING="${SGLANG_GGUF_HUMMING:-0}" \
    SGLANG_DIAG_DUMP_PAGES="${SGLANG_DIAG_DUMP_PAGES:-}" \
    SGLANG_TREE_LIFECYCLE_TRACE="${SGLANG_TREE_LIFECYCLE_TRACE:-}" \
    RUN12B_HOLD_FILE="$HOLD_FILE" \
  PORT="$PORT" bash "$RUNS/run_12b.sh" "$OUT/cell" \
    --context-length 32768 --max-running-requests 32 --mem-fraction-static .96 \
    --max-total-tokens "$FULL_TOKENS" \
    --kv-cache-dtype fp8_e5m2 --attention-backend triton \
    --disable-prefill-cuda-graph --chunked-prefill-size 2048 \
    --cuda-graph-max-bs-decode 32 \
    --enable-hierarchical-cache --hicache-write-policy "$WRITE_POLICY" \
    --hicache-io-backend kernel --hicache-mem-layout page_first \
    --hicache-host-memory-mode cache --hicache-size "$HCSIZE" \
  >"$OUT/wrapper.log" 2>&1 &
WRAP=$!

ready=0
for _ in $(seq 1 600); do
  if grep -q '^READY' "$OUT/cell/status.txt" 2>/dev/null; then ready=1; break; fi
  grep -q 'READY_FAILED' "$OUT/cell/status.txt" 2>/dev/null && break
  kill -0 "$WRAP" 2>/dev/null || break
  sleep 2
done
if [[ $ready != 1 ]]; then
  echo "L2_SERVER_NOT_READY" >&2
  tail -20 "$OUT/cell/server.log" >&2 || true
  exit 1
fi

log="$OUT/cell/server.log"
full_tokens=$(grep 'Full KV Cache is allocated' "$log" | tail -1 | grep -oE '#tokens: [0-9]+' | awk '{print $2}')
swa_tokens=$(grep 'SWA KV Cache is allocated' "$log" | tail -1 | grep -oE '#tokens: [0-9]+' | awk '{print $2}')
printf 'full_device_tokens=%s\nswa_device_tokens=%s\n' "$full_tokens" "$swa_tokens" >"$OUT/device-pool.txt"
if [[ $full_tokens != "$FULL_TOKENS" || -z $swa_tokens || $swa_tokens -lt $FLOOR || $swa_tokens -gt $((FLOOR + 64)) ]]; then
  echo "L2_POOL_MISMATCH full=${full_tokens:-missing} expected=$FULL_TOKENS swa=${swa_tokens:-missing} floor=$FLOOR" >&2
  exit 1
fi
if ! grep -q "'hicache_storage_backend': None" "$log"; then
  echo "L2_STORAGE_BACKEND_PRESENT (this cell must be L2-only)" >&2
  exit 1
fi
# Fail closed on a vacuous arm: the workload must exceed the device pool, or the
# target prefix is never demoted and the "restored" pass is served by L1.
resident=$(( TARGET + FILLER_TOKENS * FILLER_COUNT ))
if (( FULL_TOKENS >= resident )); then
  echo "L2_NO_DEVICE_PRESSURE full=$FULL_TOKENS workload=$resident (need full < target+fillers)" >&2
  exit 1
fi
# A single request may not exceed the served context length (32,768 here).
if (( FILLER_TOKENS + 1 > 32768 )); then
  echo "L2_FILLER_TOO_LONG filler=$FILLER_TOKENS context=32768" >&2
  exit 1
fi
printf 'device_pressure_ok=1\nworkload_tokens=%s\n' "$resident" >>"$OUT/device-pool.txt"

L2_TARGET_TOKENS="$TARGET" L2_FILLER_TOKENS="$FILLER_TOKENS" L2_FILLER_COUNT="$FILLER_COUNT" \
  L2_SUFFIXES="${L2_SUFFIXES:-}" \
  T013_SERVER_LOG="$log" PYTHONPATH="$ROOT/python:$AOT" PYTHONNOUSERSITE=1 \
  timeout 2400 "$PYTHON" "$RUNS/t0192/l2_probe.py" "$PORT" "$OUT/l2.json" \
  >"$OUT/l2.log" 2>&1 || {
    cat "$OUT/l2.log" >&2
    touch "$HOLD_FILE"; wait "$WRAP" || true; WRAP=; HOLD_FILE=
    echo L2_PROBE_FAILED >"$OUT/status.txt"
    exit 1
  }
cp "$OUT/l2.json" "$OUT/l2-probe-raw.json"
touch "$HOLD_FILE"
wait "$WRAP" || true
WRAP=
HOLD_FILE=
echo "DONE $(date -Is)" >"$OUT/status.txt"
