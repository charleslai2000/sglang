#!/usr/bin/env bash
# T021 — arm A (llama.cpp, FP16 KV) end to end.
#
# RULER is restricted to the three subsets every arm has (niah_single_1,
# niah_multiquery, vt) at 8K/16K/30K; the paired analysis uses the intersection,
# so arm C's extra subsets are reported but not paired.
set -Eeuo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
VENV=/home/ubuntu/venvs/sglang-3090
DATA=/data/sglang-hicache/gemma4-12b/runs/t021
mkdir -p "$DATA/a"
bash "$HERE/serve_arm.sh" a 31903 long2 t021-a > "$DATA/a/run-a.log" 2>&1 &
SP=$!
trap 'kill $SP 2>/dev/null || true' EXIT
for i in $(seq 1 240); do curl -sf -o /dev/null http://127.0.0.1:31903/health && break; sleep 10; done
for i in $(seq 1 60); do curl -sf -o /dev/null http://127.0.0.1:31903/health && break; sleep 10; done

echo "health ok"; sed -n 1,12p "$DATA/a/long2/manifest.txt"

bash "$HERE/eval_lm.sh" a 31903 t021-a-mmlu_pro mmlu_pro 8 1024 60
bash "$HERE/eval_lm.sh" a 31903 t021-a-gpqa gpqa_diamond_cot_zeroshot 8 1024
bash "$HERE/eval_lm.sh" a 31903 t021-a-ifeval ifeval 8 1024

for L in 8192 16384 30720; do
  case "$L" in 30720) C=4 ;; 16384) C=6 ;; *) C=8 ;; esac
  for T in niah_single_1 niah_multiquery vt; do
    "$VENV/bin/python" "$HERE/ruler_run.py" --arm a --port 31903 --length "$L" --task "$T" --concurrency "$C"
  done
done
"$VENV/bin/python" "$HERE/ruler_score.py" --arms a

"$VENV/bin/python" "$HERE/mc2_run.py" --arm a --scorer "$HERE/t021_score"
"$VENV/bin/python" "$HERE/c32_regression.py" --arm a --port 31903 --items 64 --max-tokens 64
echo ARM_A_DONE
