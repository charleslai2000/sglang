#!/usr/bin/env bash
# T021.2 official-route replay pair with only C-side prompt capacity corrected.
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-hicache
VENV=/home/ubuntu/venvs/sglang-3090
SERVE=$ROOT/control/gemma4-12b-quality-qualification/runs/serve_arm.sh
ARM=${1:?a|c}; RUN=${2:?absolute durable run directory}; PORT=${3:?port}
[[ "$ARM" == a || "$ARM" == c ]] || exit 2
mkdir -p "$RUN"; exec > >(tee -a "$RUN/wrapper.log") 2>&1
printf 'start_utc=%s\narm=%s\nrun=%s\nport=%s\ntimeout_s=32400\n' "$(date -u +%FT%TZ)" "$ARM" "$RUN" "$PORT" > "$RUN/intent.txt"
printf 'repo_head=%s\nmodel_sha256=%s\nmodel=%s\nfixture=official lm_eval 0.4.13 MMLU-Pro limit=60/subject, expected shared n=840\n' "$(git -C "$ROOT" rev-parse HEAD)" "$(sha256sum /data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf | cut -d' ' -f1)" /data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf >> "$RUN/intent.txt"
printf 'A retains official chat route (8 workers, HF tokenizer arg configured, tokenized_requests=False; actual adapter logs tokenizer=None and Question: stop). C retains official completion route (16 workers, HF tokenizer, Question:+<eos> stops) with only max_length raised 2048->4096, enough for all fixture prompts with max_gen_toks=1024. Both greedy seed=0, unchanged prompts/scorer, frozen C compute; historical T021 artifacts untouched.\n' >> "$RUN/intent.txt"
flock -n /tmp/f1-r16b-gpu-exclusive.lock -c 'echo GPU_LOCK_FREE' || { echo gpu-lock-busy; exit 3; }
if pgrep -af 'llama-server|sglang.launch_server' | grep -v grep; then echo conflicting-model-service; exit 4; fi
service_pid=''
cleanup(){ rc=$?; if [[ -n "$service_pid" ]]; then kill -TERM -- -"$service_pid" 2>/dev/null || true; sleep 2; kill -KILL -- -"$service_pid" 2>/dev/null || true; wait "$service_pid" 2>/dev/null || true; fi; echo "$rc" > "$RUN/exit.txt"; echo "cleanup_utc=$(date -u +%FT%TZ) rc=$rc"; }
trap cleanup EXIT INT TERM
if [[ "$ARM" == c ]]; then export FULL_OVERRIDE=65536 SWA_OVERRIDE=32768 KV_DTYPE=fp8_e5m2 PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True; PROFILE=short; else PROFILE=long2; fi
setsid timeout --signal=TERM --kill-after=30s 32400 "$SERVE" "$ARM" "$PORT" "$PROFILE" t0212-full-context-official-route-"$ARM" >"$RUN/server.log" 2>&1 & service_pid=$!
ready=0
for _ in $(seq 1 600); do
  if curl -fsS "http://127.0.0.1:$PORT/health" >"$RUN/health.json" 2>/dev/null; then ready=1; break; fi
  if ! kill -0 "$service_pid" 2>/dev/null; then echo service-exited-before-ready; exit 10; fi
  sleep 2
done
if [[ $ready != 1 ]]; then echo readiness-timeout; exit 11; fi
echo "ready_utc=$(date -u +%FT%TZ)" >> "$RUN/intent.txt"
export HF_HUB_OFFLINE=0 TRANSFORMERS_OFFLINE=0 HF_DATASETS_OFFLINE=0 PYTHONNOUSERSITE=1
export PYTHONPATH="$ROOT/python:$VENV/lib/python3.12/site-packages"
if [[ "$ARM" == c ]]; then
  BACKEND=local-completions; CONC=16; TOKREQ=True; URL="http://127.0.0.1:$PORT/v1/completions"; MODELARGS="model=gemma4,base_url=$URL,tokenizer=/data/sglang-hicache/gemma4-12b/model,num_concurrent=$CONC,max_retries=5,tokenized_requests=$TOKREQ,timeout=3600,max_length=4096"
else
  BACKEND=local-chat-completions; CONC=8; TOKREQ=False; URL="http://127.0.0.1:$PORT/v1/chat/completions"; MODELARGS="model=gemma4,base_url=$URL,tokenizer=/data/sglang-hicache/gemma4-12b/model,num_concurrent=$CONC,max_retries=5,tokenized_requests=$TOKREQ,timeout=3600"
fi
set +e
timeout --signal=TERM --kill-after=30s 30000 "$VENV/bin/python" -m lm_eval --model "$BACKEND" \
  --model_args "$MODELARGS" \
  --tasks mmlu_pro --include_path "$ROOT/control/gemma4-12b-quality-qualification/runs/lm_tasks" \
  --apply_chat_template --fewshot_as_multiturn \
  --gen_kwargs 'temperature=0,do_sample=false,max_gen_toks=1024' \
  --batch_size 1 --seed 0 --limit 60 --log_samples \
  --output_path "$RUN/lm_eval" >"$RUN/lm_eval.log" 2>&1
rc=$?
set -e
cat "$RUN/lm_eval.log" >> "$RUN/wrapper.log"
exit "$rc"
