#!/usr/bin/env bash
set -Eeuo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
DATA=/data/sglang-hicache/gemma4-12b/runs/t021
bash "$HERE/serve_arm.sh" c 31901 short t021-c-mc2-native-smoke > "$DATA/c/mc2-native-smoke.log" 2>&1 &
SP=$!
trap 'kill "$SP" 2>/dev/null || true' EXIT
for i in $(seq 1 120); do
  if curl -sf -o /dev/null http://127.0.0.1:31901/health; then break; fi
  sleep 10
done
curl -sf -o /dev/null http://127.0.0.1:31901/health || { echo 'server failed readiness' >&2; exit 1; }
/home/ubuntu/venvs/sglang-3090/bin/python "$HERE/probe_mc2_native.py" 31901
