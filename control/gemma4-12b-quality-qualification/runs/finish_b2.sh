#!/usr/bin/env bash
set -Eeuo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
VENV=/home/ubuntu/venvs/sglang-3090
DATA=/data/sglang-hicache/gemma4-12b/runs/t021
bash "$HERE/serve_arm.sh" b 31902 short t021-b-vt16 > "$DATA/b/vt16.log" 2>&1 &
SP=$!
trap 'kill $SP 2>/dev/null || true' EXIT
for i in $(seq 1 120); do curl -sf -o /dev/null http://127.0.0.1:31902/health && break; sleep 10; done
"$VENV/bin/python" "$HERE/ruler_run.py" --arm b --port 31902 --length 16384 --task vt --concurrency 6
"$VENV/bin/python" "$HERE/ruler_score.py" --arms b c | grep -E "vt@"
echo FINISH_B2_DONE
