#!/usr/bin/env bash
# T021 — generate the shared RULER item set (one set, used by every arm).
#
#   gen_ruler.sh
#
# 5 synthetic subsets x 3 lengths x 40 samples, fixed seeds. RULER's own
# prepare.py generates the items; `--model_template_type base` keeps the prompt
# as plain text so that every arm wraps it with the same chat template at
# inference time (the GGUF embeds a byte-identical copy of chat_template.jinja).
set -Eeuo pipefail
RULER=/home/ubuntu/workspaces/3rdparty/RULER-t021
VENV=/home/ubuntu/venvs/sglang-3090
TOK=/data/sglang-hicache/gemma4-12b/model
OUT=/data/sglang-hicache/gemma4-12b/runs/t021/ruler-data
SUBSETS=${SUBSETS:-"niah_single_1 niah_multikey_2 niah_multiquery vt cwe"}
LENGTHS=${LENGTHS:-"8192 16384 30720"}
N=${N:-40}

export PATH="$VENV/bin:$PATH"   # RULER's prepare.py shells out to bare `python`
export NLTK_ALLOW_PROXIED_URLOPEN=1
mkdir -p "$OUT"
for L in $LENGTHS; do
  for T in $SUBSETS; do
    if [ -s "$OUT/$L/$T/validation.jsonl" ]; then
      echo "skip $L $T (exists)"; continue
    fi
    echo "=== gen $T @ $L ==="
    ( cd "$RULER/scripts/data" && "$VENV/bin/python" prepare.py \
        --save_dir "$OUT/$L" --benchmark synthetic --task "$T" \
        --tokenizer_type hf --tokenizer_path "$TOK" \
        --max_seq_length "$L" --num_samples "$N" --random_seed 42 \
        --model_template_type base --remove_newline_tab ) || echo "FAILED $T $L"
  done
done
find "$OUT" -name validation.jsonl | sort | xargs -r wc -l | tail -20
