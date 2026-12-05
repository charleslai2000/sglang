#!/usr/bin/env bash
# Bounded protocol-aligned GPQA Diamond A/B/C evaluation, serialized by GPU lock.
set -Eeuo pipefail
ROOT=/tmp/sglang-t0212-b-e57afa
CONTROL=/home/ubuntu/workspaces/3rdparty/sglang-hicache/control/gemma4-12b-correctness-closure/runs
VENV=/home/ubuntu/venvs/sglang-3090
AOT=/data/sglang-hicache/g2-quasar-runs/20261110T-g2-postrope-e5m2-quality/aot-sm86-package
MODEL=/data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf
TOK=/data/sglang-hicache/gemma4-12b/model
LLAMA=/home/ubuntu/workspaces/3rdparty/llama.cpp-t021/build/bin/llama-server
DATA=/data/sglang-hicache/gemma4-12b/runs/t0212/expansion-20261203/remaining-suite-r1
a=31921; b=31922; c=31923
RUN=$DATA/gpqa-common-chat
LOCK=/tmp/f1-r16b-gpu-exclusive.lock
[[ $(git -C "$ROOT" rev-parse HEAD) == e57afa2289b8b1a04f88f588c5cd5f6727ba83bb ]]
[[ -z $(git -C "$ROOT" status --porcelain) ]] || { echo 'isolated stock worktree not clean'; exit 19; }
[[ $(sha256sum "$MODEL" | cut -d' ' -f1) == 93567e57a8fe10b23569b9d9ec38cd005deedf71e29477c421a4b83f418a538b ]]
for arm in a b c; do [[ ! -e "$RUN/$arm/generate.json" ]] || { echo "refusing overwrite $arm"; exit 20; }; done
if [[ -d "$RUN/invalid-attempt-unbounded" ]]; then echo preserved-invalid-attempt=true; fi
mkdir -p "$RUN"; exec > >(tee -a "$RUN/orchestrator.log") 2>&1
echo "start_utc=$(date -u +%FT%TZ) source=$ROOT head=$(git -C "$ROOT" rev-parse HEAD) model_sha256=$(sha256sum "$MODEL" | cut -d' ' -f1)" >> "$RUN/launch-manifest.txt"
exec 9>"$LOCK"; flock -n 9 || { echo GPU_LOCK_BUSY; exit 3; }
if pgrep -af 'llama-server|sglang.launch_server|lm_eval' | grep -v grep; then echo conflicting-model-service; exit 4; fi

run_arm() {
  local arm=$1 port=$2 run=$RUN/$1 service_pid='' rc=0
  local saved_service_pid saved_arm saved_run
  mkdir -p "$run"
  echo "arm=$arm start=$(date -u +%FT%TZ) port=$port head=$(git -C "$ROOT" rev-parse HEAD)" | tee "$run/intent.txt"
  if [[ $arm == a ]]; then
    CMD=("$LLAMA" -m "$MODEL" --jinja --reasoning off -c 262144 -np 16 -ngl 99 --cache-type-k f16 --cache-type-v f16 --host 127.0.0.1 --port "$port" --seed 0 --metrics --no-warmup)
    echo 'A request max_tokens=1024 is explicit and verified by client transport.' > "$run/generation-config.txt"
    printf 'argv=%q ' "${CMD[@]}" > "$run/launch-argv.txt"; echo >> "$run/launch-argv.txt"
    setsid timeout --signal=TERM --kill-after=30s 14400 "${CMD[@]}" > "$run/server.log" 2>&1 & service_pid=$!
  else
    export PYTHONNOUSERSITE=1
    export PYTHONPATH="$AOT:$ROOT/python:$VENV/lib/python3.12/site-packages:$ROOT/python/sglang/kernels/aot/python"
    export LD_LIBRARY_PATH="$VENV/lib/python3.12/site-packages/torch/lib:/usr/local/cuda-12.9/lib64${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
    export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_DATASETS_OFFLINE=1 PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
    export SGLANG_T011_BF16_PREFIX_BUDGET_MB=128 SGLANG_GEMMA4_SWA_POOL_TOKENS=49152
    if [[ $arm == b ]]; then
      export SGLANG_GGUF_HUMMING=0 SGLANG_GGUF_FUSED_Q6K_HEAD=0 SGLANG_GGUF_CHUNKED_LMHEAD=0 SGLANG_FA2_RAGGED_EXTEND=0 SGLANG_HUMMING_DECODE_TUNING='' SGLANG_CTWNA16_HUMMING=0 SGLANG_GEMMA4_SWA_FLASHINFER_DECODE=0
    else
      export SGLANG_GGUF_HUMMING=1 SGLANG_GGUF_FUSED_Q6K_HEAD=1 SGLANG_GGUF_CHUNKED_LMHEAD=1 SGLANG_FA2_RAGGED_EXTEND=1 SGLANG_HUMMING_DECODE_TUNING=cta2
    fi
    CMD=("$VENV/bin/python" -u -m sglang.launch_server --model-path "$MODEL" --tokenizer-path "$TOK" --host 127.0.0.1 --port "$port" --context-length 32768 --max-running-requests 32 --max-total-tokens 131072 --mem-fraction-static .96 --kv-cache-dtype fp8_e5m2 --attention-backend triton --cuda-graph-backend-decode full --cuda-graph-max-bs-decode 32 --disable-prefill-cuda-graph --chunked-prefill-size 4096 --log-level info)
    printf 'argv=%q ' "${CMD[@]}" > "$run/launch-argv.txt"; echo >> "$run/launch-argv.txt"
    env | sort | grep -E '^(SGLANG_(GGUF|FA2|HUMMING|CTWNA16|GEMMA4)|PYTORCH_CUDA_ALLOC_CONF|PYTHONPATH)=' > "$run/compute-env.txt"
    setsid timeout --signal=TERM --kill-after=30s 14400 "${CMD[@]}" > "$run/server.log" 2>&1 & service_pid=$!
  fi
  cleanup() {
    rc=$?; trap - EXIT INT TERM
    trap - EXIT INT TERM
    kill -TERM -- -"$saved_service_pid" 2>/dev/null || true
    for _ in $(seq 1 30); do kill -0 "$saved_service_pid" 2>/dev/null || break; sleep 1; done
    if kill -0 "$saved_service_pid" 2>/dev/null; then kill -KILL -- -"$saved_service_pid" 2>/dev/null || true; fi
    wait "$saved_service_pid" 2>/dev/null || true
    echo "$rc" > "$saved_run/exit.txt"
    echo "cleanup_utc=$(date -u +%FT%TZ) arm=$saved_arm rc=$rc" | tee -a "$RUN/orchestrator.log"
  }
  saved_service_pid=$service_pid saved_arm=$arm saved_run=$run
  trap cleanup EXIT INT TERM
  local ready=0
  for _ in $(seq 1 600); do
    if curl -fsS "http://127.0.0.1:$port/health" > "$run/health.json" 2>/dev/null; then ready=1; break; fi
    kill -0 "$service_pid" 2>/dev/null || { echo "arm=$arm server-exited-before-ready"; return 10; }
    sleep 2
  done
  [[ $ready == 1 ]] || { echo "arm=$arm readiness-timeout"; return 11; }
  if [[ $arm == b || $arm == c ]]; then
    grep -Eq 'KV Cache dtype: fp8_e5m2|dtype: torch\.float8_e5m2' "$run/server.log" || { echo KV_DTYPE_NOT_CONFIRMED; return 12; }
  fi
  local ref=()
  [[ $arm == a ]] || ref=(--reference-prompts "$RUN/a/generate-prompts.jsonl")
  "$VENV/bin/python" "$CONTROL/run_t0212_gpqa_chat_arm.py" --arm "$arm" --base-url "http://127.0.0.1:$port" \
    --source-a "$DATA/a/lm-eval/t021-a-gpqa/gemma4/samples_gpqa_diamond_cot_zeroshot_2026-12-04T08-20-25.005372.jsonl" \
    --source-b "$DATA/b/lm-eval/t021-b-gpqa/gemma4/samples_gpqa_diamond_cot_zeroshot_2026-12-04T11-12-01.636697.jsonl" \
    --source-c "$DATA/c/lm-eval/t021-c-authorized-gpqa/gemma4/samples_gpqa_diamond_cot_zeroshot_2026-12-05T11-17-58.818020.jsonl" \
    --out "$run/generate.json" "${ref[@]}"
  return 0
}

(set -E; run_arm a "$a")
(set -E; run_arm b "$b")
(set -E; run_arm c "$c")
echo "all_arms_complete_utc=$(date -u +%FT%TZ)"
