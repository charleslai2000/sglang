#!/usr/bin/env bash
# Is the 16-point MMLU-Pro gap caused by the fp8 KV cache?
#
# Same frozen L1 tree, same prompts, same greedy decoding; the only change is
# --kv-cache-dtype bf16 instead of fp8_e5m2. Pools are sized for bf16 (twice the
# bytes per token) so the run is capacity-clean rather than memory-starved.
set -Eeuo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
VENV=/home/ubuntu/venvs/sglang-3090
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-hicache
DATA=/data/sglang-hicache/gemma4-12b/runs/t021
TAG=${1:-t021-c-bf16kv}
export KV_DTYPE=bf16 FULL_OVERRIDE=65536 SWA_OVERRIDE=32768
bash "$HERE/serve_arm.sh" c 31901 short "$TAG" > "$DATA/c/$TAG.log" 2>&1 &
SP=$!
trap 'kill $SP 2>/dev/null || true' EXIT
for i in $(seq 1 120); do curl -sf -o /dev/null http://127.0.0.1:31901/health && break; sleep 10; done
head -20 "$DATA/c/short/manifest.txt"
"$VENV/bin/python" "$HERE/lm_proxy.py" --listen 31911 --target 31901 > "$DATA/c/lm-proxy-$TAG.log" 2>&1 &
PP=$!
trap 'kill $PP $SP 2>/dev/null || true' EXIT
sleep 2
bash "$HERE/eval_lm.sh" c 31911 "$TAG-mmlu_pro" mmlu_pro 16 1024 60
echo PROBE_C_BF16_DONE
