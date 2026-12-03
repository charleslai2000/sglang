#!/usr/bin/env bash
# Bounded same-service A/B of official C completion stop lists; no shared T021 paths.
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-hicache
VENV=/home/ubuntu/venvs/sglang-3090
AOT=/data/sglang-hicache/g2-quasar-runs/20261110T-g2-postrope-e5m2-quality/aot-sm86-package
MODEL=/data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf
TOK=/data/sglang-hicache/gemma4-12b/model
RUN=${1:?absolute durable run directory}; PORT=${2:?port}; PROXY_PORT=${3:?proxy port}; CASES=${4:?durable exact subset JSON}
mkdir -p "$RUN"; exec > >(tee -a "$RUN/wrapper.log") 2>&1
printf 'start_utc=%s\nrun=%s\nport=%s\nproxy_port=%s\ntimeout_s=21600\nfixture=%s\n' "$(date -u +%FT%TZ)" "$RUN" "$PORT" "$PROXY_PORT" "$CASES" > "$RUN/intent.txt"
printf 'C-only controlled stop-list A/B: fixed official-disagreement prompt-ID arrays, official /v1/completions through lm_eval singleton-batch proxy, max_tokens=1024, temperature=0, seed=0, workers=16; phase order Question: only then Question:+<eos>. Same server, same prompt order, same conditions except stop-list. Frozen production FP8 E5M2 + L1. Run timeout 21600s, readiness <=1200s, cleanup owns this service/proxy.\n' >> "$RUN/intent.txt"
printf 'model_sha256=%s\nrepo_head=%s\n' "$(sha256sum "$MODEL"|cut -d' ' -f1)" "$(git -C "$ROOT" rev-parse HEAD)" >> "$RUN/intent.txt"
exec 9>/tmp/f1-r16b-gpu-exclusive.lock
flock -n 9 || { echo gpu-lock-busy; exit 3; }
if pgrep -af 'llama-server|sglang.launch_server' | grep -v grep; then echo conflicting-model-service; exit 4; fi
server_pid=''; proxy_pid=''
cleanup(){ rc=$?; if [[ -n "$server_pid" ]]; then kill -TERM -- -"$server_pid" 2>/dev/null || true; sleep 2; kill -KILL -- -"$server_pid" 2>/dev/null || true; wait "$server_pid" 2>/dev/null || true; fi; if [[ -n "$proxy_pid" ]]; then kill "$proxy_pid" 2>/dev/null || true; wait "$proxy_pid" 2>/dev/null || true; fi; echo "$rc" > "$RUN/exit.txt"; echo "cleanup_utc=$(date -u +%FT%TZ) rc=$rc"; }
trap cleanup EXIT INT TERM
export PYTHONNOUSERSITE=1 PYTHONPATH="$AOT:$ROOT/python:$VENV/lib/python3.12/site-packages:$ROOT/python/sglang/kernels/aot/python"
export LD_LIBRARY_PATH="$VENV/lib/python3.12/site-packages/torch/lib:/usr/local/cuda-12.9/lib64"
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_DATASETS_OFFLINE=1 PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
export FULL_OVERRIDE=65536 SWA_OVERRIDE=32768 KV_DTYPE=fp8_e5m2 SGLANG_T011_BF16_PREFIX_BUDGET_MB=128 SGLANG_GEMMA4_SWA_POOL_TOKENS=32768
export SGLANG_GGUF_HUMMING=1 SGLANG_GGUF_FUSED_Q6K_HEAD=1 SGLANG_GGUF_CHUNKED_LMHEAD=1 SGLANG_FA2_RAGGED_EXTEND=1 SGLANG_HUMMING_DECODE_TUNING=cta2
SERVER_ARGS=(--model-path "$MODEL" --tokenizer-path "$TOK" --host 127.0.0.1 --port "$PORT" --context-length 32768 --max-running-requests 32 --max-total-tokens 65536 --mem-fraction-static .96 --kv-cache-dtype fp8_e5m2 --attention-backend triton --cuda-graph-backend-decode full --cuda-graph-max-bs-decode 32 --disable-prefill-cuda-graph --chunked-prefill-size 4096 --log-level info)
setsid timeout --signal=TERM --kill-after=30s 20000 "$VENV/bin/python" -u -m sglang.launch_server "${SERVER_ARGS[@]}" >"$RUN/server.log" 2>&1 & server_pid=$!
ready=0; for _ in $(seq 1 600); do curl -fsS "http://127.0.0.1:$PORT/health" >"$RUN/health.json" 2>/dev/null && { ready=1; break; }; kill -0 "$server_pid" 2>/dev/null || { echo server-exited-before-ready; exit 10; }; sleep 2; done
[[ $ready == 1 ]] || { echo server-readiness-timeout; exit 11; }
echo "ready_utc=$(date -u +%FT%TZ)" >> "$RUN/intent.txt"
"$VENV/bin/python" "$ROOT/control/gemma4-12b-quality-qualification/runs/lm_proxy.py" --listen "$PROXY_PORT" --target "$PORT" >"$RUN/proxy.log" 2>&1 & proxy_pid=$!
proxy_ready=0; for _ in $(seq 1 50); do curl -fsS "http://127.0.0.1:$PROXY_PORT/health" >/dev/null 2>&1 && { proxy_ready=1; break; }; kill -0 "$proxy_pid" 2>/dev/null || { echo proxy-exited; exit 12; }; sleep 1; done
[[ $proxy_ready == 1 ]] || { echo proxy-readiness-timeout; exit 13; }
printf 'phase0_start_utc=%s\n' "$(date -u +%FT%TZ)" >> "$RUN/intent.txt"
"$VENV/bin/python" "$ROOT/control/gemma4-12b-correctness-closure/runs/run_t0212_stop_ab.py" --port "$PROXY_PORT" --cases "$CASES" --out "$RUN/question-only.json" --workers 16 --max-tokens 1024 --seed 0 --stop-mode question_only | tee "$RUN/question-only.log"
printf 'phase1_start_utc=%s\n' "$(date -u +%FT%TZ)" >> "$RUN/intent.txt"
"$VENV/bin/python" "$ROOT/control/gemma4-12b-correctness-closure/runs/run_t0212_stop_ab.py" --port "$PROXY_PORT" --cases "$CASES" --out "$RUN/question-eos.json" --workers 16 --max-tokens 1024 --seed 0 --stop-mode question_and_eos | tee "$RUN/question-eos.log"
"$VENV/bin/python" "$ROOT/control/gemma4-12b-correctness-closure/runs/analyze_t0212_stop_ab.py" --question-only "$RUN/question-only.json" --question-eos "$RUN/question-eos.json" --out "$RUN/analysis.json" | tee "$RUN/analysis.log"
