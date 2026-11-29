#!/usr/bin/env bash
# T018 memory probe: load the model once and stop, recording per-layer resident
# bytes (SGLANG_GGUF_HUMMING_MEM) with Humming on or off.
#
#   t018_mem_probe.sh <out-dir> <humming 0|1>
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-hicache
RUNS=$ROOT/control/gemma4-12b-qat-gguf-compact/runs
OUT=${1:?usage: t018_mem_probe.sh <out-dir> <0|1>}
HUMMING=${2:?0|1}
PORT=${PORT:-31601}
DIR=$OUT/cell
mkdir -p "$OUT"
rm -f "$OUT/mem.jsonl" "$OUT/hold"

env PORT="$PORT" SGLANG_GGUF_HUMMING="$HUMMING" \
    SGLANG_GGUF_HUMMING_RELEASE_CACHE="${RELEASE_CACHE:-0}" \
    SGLANG_GGUF_HUMMING_MEM_SNAPSHOT="${MEM_SNAPSHOT:-0}" \
    SGLANG_GGUF_HUMMING_MEM="$OUT/mem.jsonl" \
    SGLANG_GEMMA4_SWA_POOL_TOKENS=40960 \
    RUN12B_HOLD_FILE=$OUT/hold \
  bash "$RUNS/run_12b.sh" "$DIR" \
    --context-length 32768 --max-running-requests 32 \
    --mem-fraction-static .96 --max-total-tokens 1146880 \
    --kv-cache-dtype fp8_e5m2 --attention-backend triton \
    --cuda-graph-backend-decode full --cuda-graph-max-bs-decode 32 \
    --disable-prefill-cuda-graph --skip-server-warmup \
    > "$OUT/wrapper.log" 2>&1 &
WRAP=$!
for _ in $(seq 1 240); do
  if grep -q '^READY' "$DIR/status.txt" 2>/dev/null; then break; fi
  grep -q 'READY_FAILED' "$DIR/status.txt" 2>/dev/null && break
  kill -0 "$WRAP" 2>/dev/null || break
  sleep 2
done
sleep 5
touch "$OUT/hold"
wait "$WRAP" || true
grep -E "Load weight end|KV Cache is allocated|max_total_num_tokens=" "$DIR/server.log" | cut -c1-190 > "$OUT/summary.txt"
grep -E "GGUF->Humming memory|GGUF->Humming skipped" "$DIR/server.log" | tail -12 >> "$OUT/summary.txt"
cat "$OUT/summary.txt"
