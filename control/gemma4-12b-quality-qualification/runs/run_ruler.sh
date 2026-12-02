#!/usr/bin/env bash
# T021 — all RULER cells for one arm, then score.
#   run_ruler.sh <arm> <port> [lengths...]
# Concurrency is bounded by the arm's KV pool: the 30K cells need 4 slots of
# ~31k tokens each, the shorter ones fit more.
set -Eeuo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
ARM=${1:?arm}; PORT=${2:?port}; shift 2
LENGTHS=${*:-"8192 16384 30720"}
VENV=/home/ubuntu/venvs/sglang-3090
TASKS="niah_single_1 niah_multikey_2 niah_multiquery vt cwe"
for L in $LENGTHS; do
  case "$L" in
    30720) CONC=4 ;;
    16384) CONC=6 ;;
    *)     CONC=8 ;;
  esac
  for T in $TASKS; do
    "$VENV/bin/python" "$HERE/ruler_run.py" --arm "$ARM" --port "$PORT" \
      --length "$L" --task "$T" --concurrency "$CONC"
  done
done
"$VENV/bin/python" "$HERE/ruler_score.py" --arms "$ARM"
