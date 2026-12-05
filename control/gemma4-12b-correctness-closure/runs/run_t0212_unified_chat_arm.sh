#!/usr/bin/env bash
# Bounded isolated T021.2 unified-chat arm. Usage: ARM PHASE RUN_DIR PORT
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-hicache
VENV=/home/ubuntu/venvs/sglang-3090
MODEL=/data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf
TOK=/data/sglang-hicache/gemma4-12b/model
AOT=/data/sglang-hicache/g2-quasar-runs/20261110T-g2-postrope-e5m2-quality/aot-sm86-package
LLAMA=/home/ubuntu/workspaces/3rdparty/llama.cpp-t021/build/bin/llama-server
LOCK=/tmp/f1-r16b-gpu-exclusive.lock
ARM=${1:?a|c}; PHASE=${2:?tokenize|generate}; RUN=${3:?durable run dir}; PORT=${4:?port}; FIXTURE=${5:?frozen fixture JSON}
[[ $ARM == a || $ARM == c ]] || exit 2
[[ $PHASE == tokenize || $PHASE == generate ]] || exit 2
mkdir -p "$RUN"; exec > >(tee -a "$RUN/wrapper.log") 2>&1
printf 'started_utc=%s\narm=%s\nphase=%s\nport=%s\nrun=%s\ntimeout_s=32400\nrepo_head=%s\nmodel_sha256=%s\n' "$(date -u +%FT%TZ)" "$ARM" "$PHASE" "$PORT" "$RUN" "$(git -C "$ROOT" rev-parse HEAD)" "$(sha256sum "$MODEL" | cut -d' ' -f1)" > "$RUN/intent.txt"
printf 'fixture_sha256=%s\nfixture=4200 independent items; generation protocol: /v1/chat/completions, 1024 tokens, temperature 0, seed 0, stop Question: only, thinking false; concurrency=8; fixed subject/source-index order; C frozen production FP8 E5M2/L1 switches.\n' "$(sha256sum "$FIXTURE" | cut -d' ' -f1)" >> "$RUN/intent.txt"
[[ $(sha256sum "$FIXTURE" | cut -d' ' -f1) == "$(awk '$2 == "frozen-fixture.json" {print $1}' "$(dirname "$FIXTURE")/fixture.sha256")" ]] || { echo fixture-hash-manifest-mismatch; exit 5; }
[[ $(grep -c '"fewshot_prefix_source": "exact contemporaneous official A lm_eval' "$(dirname "$FIXTURE")/frozen-fixture.json") == 1 ]] || { echo official-fewshot-prefix-not-frozen; exit 8; }
for hook in SGLANG_T0212_LAYER_DUMP_DIR SGLANG_T0212_LOGITS_DUMP_DIR; do
  if [[ -n ${!hook:-} ]]; then echo "diagnostic-hook-active=$hook"; exit 6; fi
done
printf 'diagnostic_hooks=unset\n' >> "$RUN/intent.txt"
exec 9>"$LOCK"; flock -n 9 || { echo GPU_LOCK_BUSY; exit 3; }
if pgrep -af 'llama-server|sglang.launch_server|lm_eval' | grep -v grep; then echo conflicting-model-or-eval-process; exit 4; fi
service_pid=''
cleanup(){ rc=$?; trap - EXIT INT TERM; if [[ -n $service_pid ]]; then kill -TERM -- -"$service_pid" 2>/dev/null || true; for _ in $(seq 1 30); do kill -0 "$service_pid" 2>/dev/null || break; sleep 1; done; if kill -0 "$service_pid" 2>/dev/null; then kill -KILL -- -"$service_pid" 2>/dev/null || true; fi; wait "$service_pid" 2>/dev/null || true; fi; printf '%s\n' "$rc" > "$RUN/exit.txt"; printf 'ended_utc=%s rc=%s\n' "$(date -u +%FT%TZ)" "$rc"; }
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
if [[ $ARM == a ]]; then
  CMD=("$LLAMA" -m "$MODEL" --jinja --reasoning off -c 262144 -np 8 -ngl 99 --cache-type-k f16 --cache-type-v f16 --host 127.0.0.1 --port "$PORT" --seed 0 --metrics --no-warmup)
  printf 'argv=%q ' "${CMD[@]}" > "$RUN/launch-argv.txt"; printf '\n' >> "$RUN/launch-argv.txt"
  setsid timeout --signal=TERM --kill-after=30s 32400 "${CMD[@]}" > "$RUN/server.log" 2>&1 & service_pid=$!
else
  export PYTHONNOUSERSITE=1
  export PYTHONPATH="$AOT:$ROOT/python:$VENV/lib/python3.12/site-packages:$ROOT/python/sglang/kernels/aot/python"
  export LD_LIBRARY_PATH="$VENV/lib/python3.12/site-packages/torch/lib:/usr/local/cuda-12.9/lib64${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
  export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_DATASETS_OFFLINE=1 PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
  export SGLANG_T011_BF16_PREFIX_BUDGET_MB=128 SGLANG_GEMMA4_SWA_POOL_TOKENS=32768
  export SGLANG_GGUF_HUMMING=1 SGLANG_GGUF_FUSED_Q6K_HEAD=1 SGLANG_GGUF_CHUNKED_LMHEAD=1 SGLANG_FA2_RAGGED_EXTEND=1 SGLANG_HUMMING_DECODE_TUNING=cta2
  CMD=("$VENV/bin/python" -u -m sglang.launch_server --model-path "$MODEL" --tokenizer-path "$TOK" --host 127.0.0.1 --port "$PORT" --context-length 32768 --max-running-requests 32 --max-total-tokens 65536 --mem-fraction-static .96 --kv-cache-dtype fp8_e5m2 --attention-backend triton --cuda-graph-backend-decode full --cuda-graph-max-bs-decode 32 --disable-prefill-cuda-graph --chunked-prefill-size 4096 --log-level info)
  printf 'argv=%q ' "${CMD[@]}" > "$RUN/launch-argv.txt"; printf '\n' >> "$RUN/launch-argv.txt"
  setsid timeout --signal=TERM --kill-after=30s 32400 "${CMD[@]}" > "$RUN/server.log" 2>&1 & service_pid=$!
fi
ready=0
for _ in $(seq 1 600); do
  if curl -fsS "http://127.0.0.1:$PORT/health" > "$RUN/health.json" 2>/dev/null; then ready=1; break; fi
  if ! kill -0 "$service_pid" 2>/dev/null; then echo service-exited-before-ready; exit 10; fi
  sleep 2
done
[[ $ready == 1 ]] || { echo readiness-timeout; exit 11; }
echo "ready_utc=$(date -u +%FT%TZ)" >> "$RUN/intent.txt"
if [[ $ARM == c ]]; then
  grep -Eq 'KV Cache dtype: fp8_e5m2|dtype: torch\.float8_e5m2' "$RUN/server.log" || { echo C_KV_DTYPE_NOT_CONFIRMED; exit 7; }
  for expected in 'SGLANG_GGUF_HUMMING=1' 'SGLANG_GGUF_FUSED_Q6K_HEAD=1' 'SGLANG_GGUF_CHUNKED_LMHEAD=1' 'SGLANG_FA2_RAGGED_EXTEND=1' 'SGLANG_HUMMING_DECODE_TUNING=cta2'; do printf '%s\n' "$expected" >> "$RUN/frozen-compute-env.txt"; done
fi
BASE="http://127.0.0.1:$PORT"
python3 "$ROOT/control/gemma4-12b-correctness-closure/runs/run_t0212_unified_chat_pair.py" --arm "$ARM" --phase "$PHASE" --base-url "$BASE" --cases-root /data/sglang-hicache/gemma4-12b/runs/t0212 --fixture "$FIXTURE" --out "$RUN/$PHASE.json" --workers 8
if [[ $ARM == a ]]; then
  touch "$RUN/client-complete.marker"
  echo 'client completion artifact durable; stopping service'
  exit 0
fi
