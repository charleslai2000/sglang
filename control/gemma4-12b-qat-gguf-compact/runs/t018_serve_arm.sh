#!/usr/bin/env bash
# T018 correctness arm: serve the model with one arithmetic path, capture the
# frozen-token logprobs, stop.
#
#   t018_serve_arm.sh <out-dir> <native|humming|ref>
#
# Pools are deliberately small (mem-fraction .70): a 1600-token prompt with
# logprob_start_len=0 materialises a [1600, 262144] fp32 logits matrix and the
# request must not have to fight the KV pool for it.
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-hicache
RUNS=$ROOT/control/gemma4-12b-qat-gguf-compact/runs
OUT=${1:?usage: t018_serve_arm.sh <out-dir> <arm>}
ARM=${2:?native|humming|ref}
PORT=${PORT:-31611}
DIR=$OUT/cell
mkdir -p "$OUT"
rm -f "$OUT/hold"

case "$ARM" in
  native)  ENVV=(SGLANG_GGUF_HUMMING=0) ;;
  humming) ENVV=(SGLANG_GGUF_HUMMING=1) ;;
  ref)     ENVV=(SGLANG_GGUF_HUMMING=0 SGLANG_GGUF_EXACT_LINEAR=1) ;;
  *) echo "unknown arm $ARM" >&2; exit 2 ;;
esac

env PORT="$PORT" RUN12B_HOLD_FILE=$OUT/hold \
    SGLANG_GEMMA4_SWA_POOL_TOKENS=40960 "${ENVV[@]}" \
  bash "$RUNS/run_12b.sh" "$DIR" \
    --context-length 32768 --max-running-requests 8 \
    --mem-fraction-static .70 --max-total-tokens 65536 \
    --kv-cache-dtype fp8_e5m2 --attention-backend triton \
    --disable-prefill-cuda-graph --skip-server-warmup \
    --chunked-prefill-size 2048 \
    > "$OUT/wrapper.log" 2>&1 &
WRAP=$!
ready=0
for _ in $(seq 1 300); do
  if grep -q '^READY' "$DIR/status.txt" 2>/dev/null; then ready=1; break; fi
  grep -q 'READY_FAILED' "$DIR/status.txt" 2>/dev/null && break
  kill -0 "$WRAP" 2>/dev/null || break
  sleep 2
done
if [[ $ready -ne 1 ]]; then
  echo "${ARM}_NOT_READY" >&2
  tail -5 "$DIR/server.log" 2>/dev/null | sed 's/^/  | /' >&2
  touch "$OUT/hold"; wait "$WRAP" || true
  exit 1
fi
PYTHONNOUSERSITE=1 timeout 3600 \
  /home/ubuntu/venvs/sglang-3090/bin/python "$RUNS/t018_logits_client.py" \
  "$PORT" "$OUT/$ARM.json" > "$OUT/client.log" 2>&1 || echo "${ARM}_CLIENT_FAILED" >&2
sleep 5
touch "$OUT/hold"
wait "$WRAP" || true
grep -E "Load weight end|max_total_num_tokens=" "$DIR/server.log" | cut -c1-180 > "$OUT/summary.txt"
tail -6 "$OUT/client.log"
