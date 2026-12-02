#!/usr/bin/env bash
# T021 — the four short benchmarks for one arm, in one server lifetime.
#   run_short.sh <arm> <port> <tag>
set -Eeuo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
ARM=${1:?arm}; PORT=${2:?port}; TAG=${3:?tag}
# MMLU-Pro: first 3,000 items of the official test split (identical for every arm).
# 25 % of every MMLU-Pro subject (a fixed, identical item set for all arms)
bash "$HERE/eval_lm.sh" "$ARM" "$PORT" "$TAG-mmlu_pro" mmlu_pro 16 1024 0.25
bash "$HERE/eval_lm.sh" "$ARM" "$PORT" "$TAG-gpqa"    gpqa_diamond_cot_zeroshot 16 1024
bash "$HERE/eval_lm.sh" "$ARM" "$PORT" "$TAG-ifeval"  ifeval 16 1024
