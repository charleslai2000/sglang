#!/usr/bin/env bash
# Measure arm C's TruthfulQA MC2 through SGLang's native /generate prompt-logprob
# API. OpenAI echo+logprobs is explicitly unsupported by this server.
set -Eeuo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
VENV=/home/ubuntu/venvs/sglang-3090
DATA=/data/sglang-hicache/gemma4-12b/runs/t021
export T021_NSYS_SESSION=t021-trigger-c-$$
bash "$HERE/serve_arm.sh" c 31901 short t021-c-mc2 > "$DATA/c/mc2-server.log" 2>&1 &
SP=$!
trap 'kill $SP 2>/dev/null || true' EXIT
for i in $(seq 1 120); do curl -sf -o /dev/null http://127.0.0.1:31901/health && break; sleep 10; done
sleep 2
bash "$HERE/verify_triggers.sh" c 31901 25 || echo "TRIGGERS_FAILED"
"$VENV/bin/python" "$HERE/mc2_run.py" --arm c --port 31901 --concurrency 4 --out-name mc2-native.json
cp "$DATA/c/mc2-native.json" "$DATA/c/mc2.json"
"$VENV/bin/python" - <<'PY'
import json, pathlib
d = json.loads(pathlib.Path("/data/sglang-hicache/gemma4-12b/runs/t021/c/mc2-native.json").read_text())
bad = sum(1 for r in d["rows"] if r["mc2"] is None or any(not __import__('math').isfinite(x) for x in r["lls"]))
print(f"C mc2 acc={d['acc']:.4f} n={d['n']} invalid-items={bad}")
print("VERDICT", "valid" if bad == 0 else "INVALID")
PY
"$VENV/bin/python" "$HERE/c32_regression.py" --arm c --port 31901 --items 64 --max-tokens 64
echo PROBE_C_MC2_DONE
