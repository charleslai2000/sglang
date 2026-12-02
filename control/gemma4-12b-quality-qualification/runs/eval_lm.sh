#!/usr/bin/env bash
# T021 — run one LM Evaluation Harness cell against an already-running arm.
#
#   eval_lm.sh <arm> <port> <tag> <tasks> [num_concurrent] [max_gen_toks] [limit]
#
# Prompt rendering is client-side and identical for every arm: the model's own
# chat template with enable_thinking=false (its default). The two transports
# differ only in how that text reaches the engine:
#   b, c  /v1/completions with tokenised prompts (SGLang accepts ids, and its
#         echo+logprobs path is what a loglikelihood metric needs)
#   a     /v1/chat/completions with the message list, because llama.cpp does not
#         accept token-id prompts; its GGUF embeds a byte-identical copy of
#         chat_template.jinja and runs with --jinja, so the rendered text is the
#         same (verified separately by comparing prompt token counts).
# Decoding: greedy (temperature=0), one token budget per task family.
set -Eeuo pipefail
ARM=${1:?arm}
PORT=${2:?port}
TAG=${3:?tag}
TASKS=${4:?tasks}
CONC=${5:-16}
MAXGEN=${6:-1024}
LIMIT=${7:-}

VENV=/home/ubuntu/venvs/sglang-3090
TOK=/data/sglang-hicache/gemma4-12b/model
DATA=/data/sglang-hicache/gemma4-12b/runs/t021/$ARM/lm-eval
mkdir -p "$DATA"

export HF_HUB_OFFLINE=0 TRANSFORMERS_OFFLINE=0 HF_DATASETS_OFFLINE=0
export PYTHONNOUSERSITE=1
export PYTHONPATH=/home/ubuntu/workspaces/3rdparty/sglang-hicache/python:$VENV/lib/python3.12/site-packages
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True

if [ "$ARM" = "a" ]; then
  MODEL_ARGS="model=gemma4,base_url=http://127.0.0.1:$PORT/v1/chat/completions,tokenizer=$TOK,num_concurrent=$CONC,max_retries=5,tokenized_requests=False,timeout=3600"
  BACKEND=local-chat-completions
else
  MODEL_ARGS="model=gemma4,base_url=http://127.0.0.1:$PORT/v1/completions,tokenizer=$TOK,num_concurrent=$CONC,max_retries=5,tokenized_requests=True,timeout=3600"
  BACKEND=local-completions
fi

"$VENV/bin/python" -m lm_eval --model "$BACKEND" \
  --model_args "$MODEL_ARGS" \
  --tasks "$TASKS" --include_path "$(dirname "$0")/lm_tasks" \
  --apply_chat_template --fewshot_as_multiturn \
  --gen_kwargs "temperature=0,do_sample=false,max_gen_toks=$MAXGEN" \
  --batch_size 1 --seed 0 ${LIMIT:+--limit $LIMIT} \
  --log_samples \
  --output_path "$DATA/$TAG" 2>&1 | tee "$DATA/$TAG.log"
