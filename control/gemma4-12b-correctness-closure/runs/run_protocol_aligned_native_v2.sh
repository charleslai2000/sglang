#!/usr/bin/env bash
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-hicache
VENV=/home/ubuntu/venvs/sglang-3090
SERVE=$ROOT/control/gemma4-12b-quality-qualification/runs/serve_arm.sh
ARM=${1:?a|c}; RUN=${2:?absolute durable run dir}; PORT=${3:?port}; CASES=${4:?case json}; MODE=${5:-matrix}
[[ "$ARM" == a || "$ARM" == c ]] || exit 2
mkdir -p "$RUN"; exec > >(tee -a "$RUN/wrapper.log") 2>&1
printf 'start_utc=%s\narm=%s\nrun=%s\nport=%s\ncases=%s\nmode=%s\ntimeout_s=21600\n' "$(date -u +%FT%TZ)" "$ARM" "$RUN" "$PORT" "$CASES" "$MODE" > "$RUN/intent.txt"
printf 'repo_head=%s\nmodel_sha256=%s\ncase_sha256=%s\n' "$(git -C "$ROOT" rev-parse HEAD)" "$(sha256sum /data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf | cut -d' ' -f1)" "$(sha256sum "$CASES" | cut -d' ' -f1)" >> "$RUN/intent.txt"
if [[ "$ARM" == a ]]; then printf 'kv_cache=f16\nllama_seed=0\n' >> "$RUN/intent.txt"; else printf 'kv_cache=fp8_e5m2\nfrozen_l1=on\n' >> "$RUN/intent.txt"; fi
printf 'sampling=greedy temperature=0; stops=[Question:,<eos>]; thinking=off,on actual prompt IDs; strict_regex=case-sensitive original regex\n' >> "$RUN/intent.txt"
if flock -n /tmp/f1-r16b-gpu-exclusive.lock -c 'echo GPU_LOCK_FREE'; then :; else echo gpu-lock-busy; exit 3; fi
if pgrep -af 'llama-server|sglang.launch_server' | grep -v grep; then echo conflicting-model-service; exit 4; fi
service_pid=''
cleanup(){ rc=$?; if [[ -n "$service_pid" ]]; then kill -TERM -- -"$service_pid" 2>/dev/null || true; sleep 2; kill -KILL -- -"$service_pid" 2>/dev/null || true; wait "$service_pid" 2>/dev/null || true; fi; echo "$rc" > "$RUN/exit.txt"; echo "cleanup_utc=$(date -u +%FT%TZ) rc=$rc"; }
trap cleanup EXIT INT TERM
if [[ "$ARM" == a ]]; then PROFILE=short; else PROFILE=short; export FULL_OVERRIDE=65536 SWA_OVERRIDE=32768 KV_DTYPE=fp8_e5m2 PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True; fi
setsid timeout --signal=TERM --kill-after=30s 20000 "$SERVE" "$ARM" "$PORT" "$PROFILE" t0212-protocol-aligned-v2 >"$RUN/server.log" 2>&1 & service_pid=$!
ready=0
for _ in $(seq 1 600); do
  if curl -fsS "http://127.0.0.1:$PORT/health" >"$RUN/health.json" 2>/dev/null; then ready=1; break; fi
  kill -0 "$service_pid" 2>/dev/null || { echo service-exited-before-ready; exit 10; }
  sleep 2
done
[[ $ready == 1 ]] || { echo readiness-timeout; exit 11; }
echo "ready_utc=$(date -u +%FT%TZ)" >> "$RUN/intent.txt"
if [[ "$MODE" == matrix ]]; then MODES=off,on; BUDGETS=1024,4096; elif [[ "$MODE" == audit136 ]]; then MODES=off; BUDGETS=1024; else echo bad-mode; exit 2; fi
timeout --signal=TERM --kill-after=30s 18000 "$VENV/bin/python" "$ROOT/control/gemma4-12b-correctness-closure/runs/run_protocol_aligned_native_v2.py" --arm "$ARM" --port "$PORT" --cases "$CASES" --out "$RUN/results.json" --modes "$MODES" --budgets "$BUDGETS" | tee "$RUN/client.log"
