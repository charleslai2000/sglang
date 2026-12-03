#!/usr/bin/env bash
# T021.2 protocol-correction confirmation: official lm-eval C path with full prompts.
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-hicache
VENV=/home/ubuntu/venvs/sglang-3090
SERVE=$ROOT/control/gemma4-12b-quality-qualification/runs/serve_arm.sh
RUN=${1:?absolute durable run directory}; PORT=${2:?port}
mkdir -p "$RUN"; exec > >(tee -a "$RUN/wrapper.log") 2>&1
printf 'start_utc=%s\nrun=%s\nport=%s\ntimeout_s=32400\narm=c\n' "$(date -u +%FT%TZ)" "$RUN" "$PORT" > "$RUN/intent.txt"
printf 'repo_head=%s\nmodel_sha256=%s\nmodel=%s\nfixture=official lm_eval 0.4.13 MMLU-Pro, limit=60 per subject, shared 840 items\n' "$(git -C "$ROOT" rev-parse HEAD)" "$(sha256sum /data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf | cut -d' ' -f1)" /data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf >> "$RUN/intent.txt"
printf 'only protocol correction: model max_length=4096 (default 2048), giving up to 3071 prompt IDs with max_gen_toks=1024; preserves all 840 fixture prompts. Official C stops Question:+<eos>, greedy, seed 0, 16 workers, strict scorer, frozen FP8 E5M2 + L1. Historical T021 files untouched.\n' >> "$RUN/intent.txt"
flock -n /tmp/f1-r16b-gpu-exclusive.lock -c 'echo GPU_LOCK_FREE' || { echo gpu-lock-busy; exit 3; }
if pgrep -af 'llama-server|sglang.launch_server' | grep -v grep; then echo conflicting-model-service; exit 4; fi
service_pid=''
cleanup(){ rc=$?; if [[ -n "$service_pid" ]]; then kill -TERM -- -"$service_pid" 2>/dev/null || true; sleep 2; kill -KILL -- -"$service_pid" 2>/dev/null || true; wait "$service_pid" 2>/dev/null || true; fi; echo "$rc" > "$RUN/exit.txt"; echo "cleanup_utc=$(date -u +%FT%TZ) rc=$rc"; }
trap cleanup EXIT INT TERM
export FULL_OVERRIDE=65536 SWA_OVERRIDE=32768 KV_DTYPE=fp8_e5m2 PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
setsid timeout --signal=TERM --kill-after=30s 32400 "$SERVE" c "$PORT" short t0212-full-context-lmeval-c >"$RUN/server.log" 2>&1 & service_pid=$!
ready=0
for _ in $(seq 1 600); do
  if curl -fsS "http://127.0.0.1:$PORT/health" >"$RUN/health.json" 2>/dev/null; then ready=1; break; fi
  kill -0 "$service_pid" 2>/dev/null || { echo service-exited-before-ready; exit 10; }
  sleep 2
done
[[ $ready == 1 ]] || { echo readiness-timeout; exit 11; }
echo "ready_utc=$(date -u +%FT%TZ)" >> "$RUN/intent.txt"
export HF_HUB_OFFLINE=0 TRANSFORMERS_OFFLINE=0 HF_DATASETS_OFFLINE=0 PYTHONNOUSERSITE=1
export PYTHONPATH="$ROOT/python:$VENV/lib/python3.12/site-packages"
timeout --signal=TERM --kill-after=30s 30000 "$VENV/bin/python" -m lm_eval --model local-completions \
  --model_args "model=gemma4,base_url=http://127.0.0.1:$PORT/v1/completions,tokenizer=/data/sglang-hicache/gemma4-12b/model,num_concurrent=16,max_retries=5,tokenized_requests=True,timeout=3600,max_length=4096" \
  --tasks mmlu_pro --include_path "$ROOT/control/gemma4-12b-quality-qualification/runs/lm_tasks" \
  --apply_chat_template --fewshot_as_multiturn \
  --gen_kwargs 'temperature=0,do_sample=false,max_gen_toks=1024' \
  --batch_size 1 --seed 0 --limit 60 --log_samples \
  --output_path "$RUN/lm_eval" 2>&1 | tee "$RUN/lm_eval.log"
