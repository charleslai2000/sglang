#!/usr/bin/env bash
# T021 — full evaluation sequence for one arm, in one server lifetime.
#
#   run_arm.sh <a|b|c> <port> <proxy_port> <profile>
#
# Order: short benchmarks -> RULER (5 subsets x 3 lengths) -> TruthfulQA MC2 ->
# c32 correctness regression. The server is started and stopped by this script.
set -Eeuo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
ARM=${1:?arm}; PORT=${2:?port}; PROXY=${3:?proxy port}; PROFILE=${4:-short}
VENV=/home/ubuntu/venvs/sglang-3090
DATA=/data/sglang-hicache/gemma4-12b/runs/t021
TAG="t021-$ARM"
mkdir -p "$DATA/$ARM"

log() { printf '\n=== %s %s\n' "$(date -u +%FT%TZ)" "$*"; }

log "start arm $ARM ($PROFILE) on :$PORT"
bash "$HERE/serve_arm.sh" "$ARM" "$PORT" "$PROFILE" "$TAG" >> "$DATA/$ARM/run-arm.log" 2>&1 &
SERVER_PID=$!
cleanup() { kill "$SERVER_PID" 2>/dev/null || true; wait "$SERVER_PID" 2>/dev/null || true; }
trap cleanup EXIT

for i in $(seq 1 180); do
  if curl -sf -o /dev/null "http://127.0.0.1:$PORT/health"; then log "healthy after ${i}0s"; break; fi
  sleep 10
  [ "$i" = 180 ] && { echo "server never became healthy" >&2; exit 1; }
done

PROXY_PID=""
if [ "$ARM" != "a" ]; then
  "$VENV/bin/python" "$HERE/lm_proxy.py" --listen "$PROXY" --target "$PORT" \
    > "$DATA/$ARM/lm-proxy.log" 2>&1 &
  PROXY_PID=$!
  sleep 2
  trap 'kill $PROXY_PID $SERVER_PID 2>/dev/null || true; wait 2>/dev/null || true' EXIT
  EVAL_PORT=$PROXY
else
  EVAL_PORT=$PORT
fi

# MMLU-Pro: 60 items per subject (840 total). Arm C additionally ran 25 % of every
# subject (3,014); the paired analysis uses the intersection, so all pairs see the
# same 840 items.
log "short benchmarks"
bash "$HERE/eval_lm.sh" "$ARM" "$EVAL_PORT" "$TAG-mmlu_pro" mmlu_pro 16 1024 60
bash "$HERE/eval_lm.sh" "$ARM" "$EVAL_PORT" "$TAG-gpqa" gpqa_diamond_cot_zeroshot 16 1024
bash "$HERE/eval_lm.sh" "$ARM" "$EVAL_PORT" "$TAG-ifeval" ifeval 16 1024

log "RULER"
bash "$HERE/run_ruler.sh" "$ARM" "$PORT"

log "TruthfulQA MC2"
if [ "$ARM" = "a" ]; then
  "$VENV/bin/python" "$HERE/mc2_run.py" --arm a --scorer "$HERE/t021_score"
else
  # concurrency 4: the echo/logprob path allocates full-prompt logits and runs
# out of memory at high concurrency (observed at 24)
"$VENV/bin/python" "$HERE/mc2_run.py" --arm "$ARM" --port "$PROXY" --concurrency 4
fi

log "c32 regression"
"$VENV/bin/python" "$HERE/c32_regression.py" --arm "$ARM" --port "$PORT" --items 64

log "arm $ARM done"
