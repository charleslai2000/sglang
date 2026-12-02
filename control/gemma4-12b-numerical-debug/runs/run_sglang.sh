#!/usr/bin/env bash
# Bounded SGLang token-ID logits capture; one c1/eager/no-Radix diagnostic worker.
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-hicache; VENV=/home/ubuntu/venvs/sglang-3090
AOT=/data/sglang-hicache/g2-quasar-runs/20261110T-g2-postrope-e5m2-quality/aot-sm86-package
MODEL=/data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf; TOK=/data/sglang-hicache/gemma4-12b/model
RUN=/data/sglang-hicache/gemma4-12b/runs/t0211; OUT=${T0211_OUT:-$RUN/sglang-bf16}; PORT=${T0211_PORT:-32122}
MAX_RUNNING=${T0211_MAX_RUNNING_REQUESTS:-1}; CONTEXT=${T0211_CONTEXT_LENGTH:-8192}; CHUNK=${T0211_CHUNKED_PREFILL_SIZE:-8192}; GRAPH=${T0211_GRAPH_BACKEND:-disabled}; MEM_FRACTION=${T0211_MEM_FRACTION:-.94}
mkdir -p "$OUT"
exec 9>/tmp/f1-r16b-gpu-exclusive.lock; flock -n 9 || { echo 'GPU lock busy' >&2; exit 3; }
export PYTHONNOUSERSITE=1 PYTHONPATH="$AOT:$ROOT/python:$VENV/lib/python3.12/site-packages:$ROOT/python/sglang/kernels/aot/python"
export LD_LIBRARY_PATH="$VENV/lib/python3.12/site-packages/torch/lib:/usr/local/cuda-12.9/lib64"
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_DATASETS_OFFLINE=1 PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
# Exact prompt logprobs create a [tokens,vocab] workspace; bound this diagnostic to 128 rows.
export SGLANG_ENABLE_LOGPROB_CHUNK=1 SGLANG_LOGPROB_CHUNK_SIZE=128
export SGLANG_SWA_EVICTION_INTERVAL=${T0211_SWA_EVICTION_INTERVAL:-1} SGLANG_GEMMA4_SWA_POOL_TOKENS=${T0211_GEMMA4_SWA_POOL_TOKENS:-0}
export SGLANG_GGUF_EXACT_LINEAR=${SGLANG_GGUF_EXACT_LINEAR:-0}
export SGLANG_GGUF_HUMMING=${T0211_GGUF_HUMMING:-0} SGLANG_GGUF_FUSED_Q6K_HEAD=${T0211_FUSED_Q6K_HEAD:-0} SGLANG_GGUF_CHUNKED_LMHEAD=${T0211_CHUNKED_LMHEAD:-0} SGLANG_FA2_RAGGED_EXTEND=${T0211_FA2:-0} SGLANG_HUMMING_DECODE_TUNING=${T0211_HUMMING_TUNING:-} SGLANG_CTWNA16_HUMMING=0 SGLANG_GEMMA4_SWA_FLASHINFER_DECODE=0
{
 echo "start=$(date -Is)"; echo "head=$(git -C "$ROOT" rev-parse HEAD)"; echo "model_sha256=$(sha256sum "$MODEL"|awk '{print $1}')"; echo "exact_linear=$SGLANG_GGUF_EXACT_LINEAR"; echo "arm=GGUF humming=$SGLANG_GGUF_HUMMING fused_q6k=$SGLANG_GGUF_FUSED_Q6K_HEAD chunked_head=$SGLANG_GGUF_CHUNKED_LMHEAD cta=$SGLANG_HUMMING_DECODE_TUNING c1/eager-or-graph=$GRAPH BF16-KV radix=disabled"; echo "port=$PORT"; echo "kv_cache_dtype=${T0211_KV_DTYPE:-bf16}"; echo "argv=python -m sglang.launch_server --tp-size 1 --dtype bfloat16 --kv-cache-dtype ${T0211_KV_DTYPE:-bf16} --disable-radix-cache --max-running-requests $MAX_RUNNING --context-length $CONTEXT --chunked-prefill-size $CHUNK --cuda-graph-backend-decode $GRAPH --cuda-graph-backend-prefill disabled --mem-fraction-static $MEM_FRACTION"
} > "$OUT/manifest.txt"
"$VENV/bin/python" -u -m sglang.launch_server --model-path "$MODEL" --tokenizer-path "$TOK" --host 127.0.0.1 --port "$PORT" --tp-size 1 --dtype bfloat16 --kv-cache-dtype "${T0211_KV_DTYPE:-bf16}" --disable-radix-cache --max-running-requests "$MAX_RUNNING" --context-length "$CONTEXT" --chunked-prefill-size "$CHUNK" --cuda-graph-backend-decode "$GRAPH" --cuda-graph-backend-prefill disabled --mem-fraction-static "$MEM_FRACTION" --attention-backend triton --log-level info >"$OUT/server.log" 2>&1 &
SP=$!
cleanup(){ kill -TERM "$SP" 2>/dev/null || true; for _ in $(seq 1 45); do kill -0 "$SP" 2>/dev/null || break; sleep 1; done; kill -KILL "$SP" 2>/dev/null || true; wait "$SP" 2>/dev/null || true; }
trap cleanup EXIT
for i in $(seq 1 240); do
  kill -0 "$SP" 2>/dev/null || { wait "$SP" || rc=$?; echo "server exited before readiness rc=${rc:-0}" >&2; exit 5; }
  if curl -sf http://127.0.0.1:$PORT/health >/dev/null; then break; fi
  sleep 3
done
curl -sf http://127.0.0.1:$PORT/health >/dev/null || { echo 'SGLang health timeout'; exit 4; }
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 PYTHONNOUSERSITE=1 "$VENV/bin/python" "$ROOT/control/gemma4-12b-numerical-debug/runs/${CAPTURE_SCRIPT:-capture_sglang.py}" --port "$PORT" --out "$OUT/logits.json" ${CAPTURE_ARGS:-}
printf 'exit=%s\n' "$?" > "$OUT/exit.txt"
