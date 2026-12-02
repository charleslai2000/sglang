#!/usr/bin/env bash
# Arm B native MC2 and stock-path trigger check. Preserve the invalid echo-based
# result under an explicit name before replacing the analysis input.
set -Eeuo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
VENV=/home/ubuntu/venvs/sglang-3090
DATA=/data/sglang-hicache/gemma4-12b/runs/t021
export T021_NSYS_SESSION=t021-trigger-b-$$
bash "$HERE/serve_arm.sh" b 31902 short t021-b-native-mc2 > "$DATA/b/native-mc2-server.log" 2>&1 &
SP=$!
trap 'kill "$SP" 2>/dev/null || true; wait "$SP" 2>/dev/null || true' EXIT
for i in $(seq 1 120); do
  if curl -sf -o /dev/null http://127.0.0.1:31902/health; then break; fi
  sleep 10
done
curl -sf -o /dev/null http://127.0.0.1:31902/health || { echo 'server failed readiness' >&2; exit 1; }
bash "$HERE/verify_triggers.sh" b 31902 25
cp -n "$DATA/b/mc2.json" "$DATA/b/mc2-echo-invalid.json" || true
"$VENV/bin/python" "$HERE/mc2_run.py" --arm b --port 31902 --concurrency 4 --out-name mc2-native.json
"$VENV/bin/python" - <<'PY'
import json, math, pathlib
p=pathlib.Path('/data/sglang-hicache/gemma4-12b/runs/t021/b/mc2-native.json')
d=json.loads(p.read_text())
bad=sum(r['mc2'] is None or any(not math.isfinite(x) for x in r['lls']) for r in d['rows'])
print(f"B native MC2 acc={d['acc']:.6f} n={d['n']} invalid={bad}")
if bad: raise SystemExit('invalid native MC2 scores')
PY
cp "$DATA/b/mc2-native.json" "$DATA/b/mc2.json"
echo B_NATIVE_MC2_DONE
