#!/usr/bin/env bash
set -Eeuo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
VENV=/home/ubuntu/venvs/sglang-3090
DATA=/data/sglang-hicache/gemma4-12b/runs/t021
bash "$HERE/serve_arm.sh" b 31902 short t021-b-rest > "$DATA/b/rest.log" 2>&1 &
SP=$!
trap 'kill $SP 2>/dev/null || true' EXIT
for i in $(seq 1 120); do curl -sf -o /dev/null http://127.0.0.1:31902/health && break; sleep 10; done
"$VENV/bin/python" "$HERE/lm_proxy.py" --listen 31912 --target 31902 > "$DATA/b/lm-proxy.log" 2>&1 &
PP=$!
trap 'kill $PP $SP 2>/dev/null || true' EXIT
sleep 2
for T in niah_single_1 niah_multiquery vt; do
  "$VENV/bin/python" "$HERE/ruler_run.py" --arm b --port 31902 --length 30720 --task "$T" --concurrency 4
done
"$VENV/bin/python" "$HERE/ruler_score.py" --arms b
"$VENV/bin/python" "$HERE/mc2_run.py" --arm b --port 31912 --concurrency 4
"$VENV/bin/python" "$HERE/c32_regression.py" --arm b --port 31902 --items 64 --max-tokens 64
echo FINISH_B_DONE
