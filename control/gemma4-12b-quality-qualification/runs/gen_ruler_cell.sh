#!/usr/bin/env bash
# T021 — generate one RULER cell.  gen_ruler_cell.sh <length> <task> [n]
set -Eeuo pipefail
RULER=/home/ubuntu/workspaces/3rdparty/RULER-t021
VENV=/home/ubuntu/venvs/sglang-3090
TOK=/data/sglang-hicache/gemma4-12b/model
OUT=/data/sglang-hicache/gemma4-12b/runs/t021/ruler-data
L=${1:?length}; T=${2:?task}; N=${3:-40}
export PATH="$VENV/bin:$PATH"
export NLTK_ALLOW_PROXIED_URLOPEN=1
mkdir -p "$OUT"
if [ -s "$OUT/$L/$T/validation.jsonl" ]; then echo "skip $L $T"; exit 0; fi
cd "$RULER/scripts/data"
"$VENV/bin/python" prepare.py --save_dir "$OUT/$L" --benchmark synthetic --task "$T" \
  --tokenizer_type hf --tokenizer_path "$TOK" --max_seq_length "$L" --num_samples "$N" \
  --random_seed 42 --model_template_type base --remove_newline_tab > "$OUT/gen-$L-$T.log" 2>&1 \
  || { echo "FAILED $L $T"; tail -5 "$OUT/gen-$L-$T.log"; exit 1; }
echo "done $L $T: $(wc -l < "$OUT/$L/$T/validation.jsonl") lines"
