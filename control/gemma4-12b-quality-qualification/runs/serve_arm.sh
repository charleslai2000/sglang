#!/usr/bin/env bash
# T021 — start one evaluation arm and keep it alive until killed.
#
#   serve_arm.sh <a|b|c> <port> <profile:short|long|c32> [tag]
#
# Arms (same checkpoint, same prompts, same greedy decoding):
#   a  llama.cpp, FP16 KV              (independent reference)
#   b  stock GGUF SGLang, FP8 KV      (native GGUF GEMMs, no T0xx optimisations)
#   c  frozen L1 SGLang, FP8 KV       (Humming + FA2 ragged extend + fused Q6_K
#                                      head + cuda graphs + Humming cta2 tuning)
#
# Everything the arm ran with is written to <DATA>/<arm>/manifest.txt before the
# port opens, so a cell can be traced back to a tree, a tag and an argv.
set -Eeuo pipefail
ARM=${1:?arm a|b|c}
PORT=${2:?port}
PROFILE=${3:?profile short|long|c32}
TAG=${4:-$(date -u +%FT%TZ | tr ':T' '--' | sed 's/Z$//')}

ROOT=/home/ubuntu/workspaces/3rdparty/sglang-hicache
VENV=/home/ubuntu/venvs/sglang-3090
AOT=/data/sglang-hicache/g2-quasar-runs/20261110T-g2-postrope-e5m2-quality/aot-sm86-package
MODEL=/data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf
TOK=/data/sglang-hicache/gemma4-12b/model
DATA=/data/sglang-hicache/gemma4-12b/runs/t021/$ARM/$PROFILE
LLAMACPP=/home/ubuntu/workspaces/3rdparty/llama.cpp-t021/build/bin
LOCK=/tmp/f1-r16b-gpu-exclusive.lock

case "$PROFILE" in
  short) FULL=${FULL_OVERRIDE:-262144}; SWA=${SWA_OVERRIDE:-65536}; CHUNK=4096; NP=8; CTX=65536 ;;  # short benchmark prompts
  long)  FULL=131072; SWA=49152; CHUNK=4096; NP=8; CTX=327680 ;;  # 30K RULER prompts, 40,960/slot
  long2) FULL=131072; SWA=49152; CHUNK=4096; NP=8; CTX=262144 ;;  # 32,768/slot: enough for 30,720-token prompts, 40 % less KV
  c32)   FULL=131072; SWA=65536; CHUNK=2048; NP=8; CTX=131072 ;;  # 32-client regression
  *) echo "unknown profile $PROFILE" >&2; exit 2 ;;
esac

mkdir -p "$DATA"
: > "$DATA/manifest.txt"
{
  echo "arm=$ARM"
  echo "profile=$PROFILE"
  echo "tag=$TAG"
  echo "started=$(date -u +%FT%TZ)"
  echo "git_commit=$(git -C "$ROOT" rev-parse HEAD)"
  echo "git_tag=$(git -C "$ROOT" describe --tags --exact-match 2>/dev/null || echo none)"
  echo "model=$MODEL"
  echo "model_sha256=$(sha256sum "$MODEL" | cut -d' ' -f1)"
  echo "tokenizer=$TOK"
  echo "kv_cache=${KV_DTYPE:-fp8_e5m2}"
  echo "pools_full=$FULL swa=$SWA chunk=$CHUNK"
  case "$ARM" in
    a) echo "engine=llama.cpp $("$LLAMACPP/llama-cli" --version 2>&1 | head -2 | tr '\n' ' ')" ;;
    b|c) echo "engine=sglang $(git -C "$ROOT" log -1 --format=%h) $(date -u +%FT%TZ)" ;;
  esac
} >> "$DATA/manifest.txt"

# One GPU workload at a time.
exec 9>"$LOCK"
flock -n 9 || { echo "GPU lock busy" >&2; exit 3; }

if [ "$ARM" = "a" ]; then
  {
    echo "argv=$LLAMACPP/llama-server -m $MODEL --jinja --chat-template-kwargs {enable_thinking:false} -c $CTX -np $NP -ngl 99 --cache-type-k f16 --cache-type-v f16 --host 127.0.0.1 --port $PORT --seed 0 --metrics --no-warmup"
  } >> "$DATA/manifest.txt"
  # --chat-template-kwargs is what puts llama.cpp in the same no-thinking mode as
  # the other arms: without it the template appends the thinking marker and the
  # prompt is 3 tokens longer, so the arms would not see the same prompt at all.
  exec "$LLAMACPP/llama-server" -m "$MODEL" --jinja \
    --chat-template-kwargs '{"enable_thinking":false}' \
    -c "$CTX" -np "$NP" -ngl 99 \
    --cache-type-k f16 --cache-type-v f16 --host 127.0.0.1 --port "$PORT" \
    --seed 0 --metrics --no-warmup >> "$DATA/server.log" 2>&1
fi

# ---- SGLang arms -----------------------------------------------------------
export PYTHONNOUSERSITE=1
export PYTHONPATH="$AOT:$ROOT/python:$VENV/lib/python3.12/site-packages:$ROOT/python/sglang/kernels/aot/python"
export LD_LIBRARY_PATH="$VENV/lib/python3.12/site-packages/torch/lib:/usr/local/cuda-12.9/lib64"
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_DATASETS_OFFLINE=1
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
# Allow explicitly requested, capacity-clean probe pools without changing the
# frozen default profile used by qualification arms.
FULL=${FULL_OVERRIDE:-$FULL}
SWA=${SWA_OVERRIDE:-$SWA}
export SGLANG_T011_BF16_PREFIX_BUDGET_MB=128
export SGLANG_GEMMA4_SWA_POOL_TOKENS="$SWA"

if [ "$ARM" = "b" ]; then
  # Stock GGUF path: every T0xx optimisation explicitly off.
  export SGLANG_GGUF_HUMMING=0
  export SGLANG_GGUF_FUSED_Q6K_HEAD=0
  export SGLANG_GGUF_CHUNKED_LMHEAD=0
  export SGLANG_FA2_RAGGED_EXTEND=0
  export SGLANG_HUMMING_DECODE_TUNING=""
  export SGLANG_CTWNA16_HUMMING=0
  export SGLANG_GEMMA4_SWA_FLASHINFER_DECODE=0
else
  # Frozen L1 tree: repository defaults are the optimized path.
  export SGLANG_GGUF_HUMMING=1
  export SGLANG_GGUF_FUSED_Q6K_HEAD=1
  export SGLANG_GGUF_CHUNKED_LMHEAD=1
  export SGLANG_FA2_RAGGED_EXTEND=1
  export SGLANG_HUMMING_DECODE_TUNING=cta2
fi

{
  echo "sglang_gguf_humming=${SGLANG_GGUF_HUMMING}"
  echo "sglang_fused_q6k_head=${SGLANG_GGUF_FUSED_Q6K_HEAD}"
  echo "sglang_chunked_lmhead=${SGLANG_GGUF_CHUNKED_LMHEAD}"
  echo "sglang_fa2_ragged_extend=${SGLANG_FA2_RAGGED_EXTEND}"
  echo "sglang_humming_decode_tuning=${SGLANG_HUMMING_DECODE_TUNING}"
  echo "argv=python -m sglang.launch_server --model-path $MODEL --tokenizer-path $TOK --host 127.0.0.1 --port $PORT --context-length 32768 --max-running-requests 32 --max-total-tokens $FULL --mem-fraction-static .96 --kv-cache-dtype ${KV_DTYPE:-fp8_e5m2} --attention-backend triton --cuda-graph-backend-decode full --cuda-graph-max-bs-decode 32 --disable-prefill-cuda-graph --chunked-prefill-size $CHUNK"
} >> "$DATA/manifest.txt"

SERVER_ARGS=(
  --model-path "$MODEL" --tokenizer-path "$TOK"
  --host 127.0.0.1 --port "$PORT"
  --context-length 32768 --max-running-requests 32 --max-total-tokens "$FULL"
  --mem-fraction-static .96 --kv-cache-dtype "${KV_DTYPE:-fp8_e5m2}" --attention-backend triton
  --cuda-graph-backend-decode full --cuda-graph-max-bs-decode 32
  --disable-prefill-cuda-graph --chunked-prefill-size "$CHUNK"
  --log-level info
)
if [[ -n ${T021_NSYS_SESSION:-} ]]; then
  exec /usr/local/bin/nsys launch --session-new="$T021_NSYS_SESSION" \
    --trace=cuda,nvtx --cuda-graph-trace=node --cuda-event-trace=false --wait=all \
    "$VENV/bin/python" -u -m sglang.launch_server "${SERVER_ARGS[@]}" \
    >> "$DATA/server.log" 2>&1
fi
exec "$VENV/bin/python" -u -m sglang.launch_server "${SERVER_ARGS[@]}" \
  >> "$DATA/server.log" 2>&1
