#!/usr/bin/env bash
# Arm A, remaining steps: TruthfulQA MC2 (needs the GPU to itself, because the
# scorer loads its own copy of the model) and the c32 regression (needs the
# server). The two cannot overlap on a 24 GB card.
set -Eeuo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
VENV=/home/ubuntu/venvs/sglang-3090
DATA=/data/sglang-hicache/gemma4-12b/runs/t021

"$VENV/bin/python" "$HERE/mc2_run.py" --arm a --scorer "$HERE/t021_score"

bash "$HERE/serve_arm.sh" a 31903 c32 t021-a-c32 > "$DATA/a/c32.log" 2>&1 &
SP=$!
trap 'kill $SP 2>/dev/null || true' EXIT
for i in $(seq 1 120); do curl -sf -o /dev/null http://127.0.0.1:31903/health && break; sleep 10; done
"$VENV/bin/python" "$HERE/c32_regression.py" --arm a --port 31903 --items 64 --max-tokens 64
echo ARM_A2_DONE
