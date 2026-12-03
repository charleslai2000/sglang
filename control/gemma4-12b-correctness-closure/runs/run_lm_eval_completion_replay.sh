#!/usr/bin/env bash
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-hicache
RUN=${RUN:?RUN must name the durable output directory}; PORT=${PORT:-30157}; PROXY_PORT=${PROXY_PORT:-31912}; CASES=${CASES:-/data/sglang-hicache/gemma4-12b/runs/t0212/protocol-cases-136.json}; WORKERS=${WORKERS:-16}; MAX_TOKENS=${MAX_TOKENS:-1024}; REPEAT=${REPEAT:-1}; WORKER_PHASES=${WORKER_PHASES:-}; SEED=${SEED:-1234}
VENV=/home/ubuntu/venvs/sglang-3090
SERVE=$ROOT/control/gemma4-12b-quality-qualification/runs/serve_arm.sh
mkdir -p "$RUN"; exec > >(tee -a "$RUN/wrapper.log") 2>&1
printf 'start_utc=%s\nrun=%s\nport=%s\nproxy_port=%s\nworkers=%s\nmax_tokens=%s\nrepeat=%s\nworker_phases=%s\nseed=%s\ncases=%s\ntimeout_s=21600\nmodel_sha256=%s\n' "$(date -u +%FT%TZ)" "$RUN" "$PORT" "$PROXY_PORT" "$WORKERS" "$MAX_TOKENS" "$REPEAT" "$WORKER_PHASES" "$SEED" "$CASES" "$(sha256sum /data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf|cut -d' ' -f1)" > "$RUN/intent.txt"
if ! flock -n /tmp/f1-r16b-gpu-exclusive.lock -c 'echo GPU_LOCK_FREE'; then echo GPU-lock-busy >&2; exit 3; fi
if pgrep -af 'llama-server|sglang.launch_server' | grep -v grep; then echo conflicting-service >&2; exit 4; fi
server_pid=''; proxy_pid=''
cleanup(){ rc=$?; if [[ -n $server_pid ]]; then kill -TERM -- -"$server_pid" 2>/dev/null || true; sleep 2; kill -KILL -- -"$server_pid" 2>/dev/null || true; wait "$server_pid" 2>/dev/null || true; fi; if [[ -n $proxy_pid ]]; then kill "$proxy_pid" 2>/dev/null || true; wait "$proxy_pid" 2>/dev/null || true; fi; echo "$rc" > "$RUN/exit.txt"; echo "cleanup_utc=$(date -u +%FT%TZ) rc=$rc"; }
trap cleanup EXIT INT TERM
export FULL_OVERRIDE=65536 SWA_OVERRIDE=32768 KV_DTYPE=fp8_e5m2 PYTHONNOUSERSITE=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_DATASETS_OFFLINE=1 PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
setsid timeout --signal=TERM --kill-after=30s 20000 "$SERVE" c "$PORT" short t0212-lmeval-replay >"$RUN/server.log" 2>&1 & server_pid=$!
ready=0; for _ in $(seq 1 600); do curl -fsS "http://127.0.0.1:$PORT/health" >"$RUN/health.json" 2>/dev/null && { ready=1; break; }; kill -0 "$server_pid" 2>/dev/null || { echo service-exited; exit 10; }; sleep 2; done
[[ $ready == 1 ]] || { echo readiness-timeout; exit 11; }
echo "ready_utc=$(date -u +%FT%TZ)" >> "$RUN/intent.txt"
"$VENV/bin/python" "$ROOT/control/gemma4-12b-quality-qualification/runs/lm_proxy.py" --listen "$PROXY_PORT" --target "$PORT" >"$RUN/proxy.log" 2>&1 & proxy_pid=$!
proxy_ready=0; for _ in $(seq 1 50); do if curl -fsS "http://127.0.0.1:$PROXY_PORT/health" >/dev/null 2>&1; then proxy_ready=1; break; fi; kill -0 "$proxy_pid" 2>/dev/null || { echo proxy-exited; exit 12; }; sleep 1; done
[[ $proxy_ready == 1 ]] || { echo proxy-readiness-timeout; exit 13; }
"$VENV/bin/python" "$ROOT/control/gemma4-12b-correctness-closure/runs/run_lm_eval_completion_replay.py" --port "$PROXY_PORT" --cases "$CASES" --out "$RUN/results.json" --workers "$WORKERS" --max-tokens "$MAX_TOKENS" --seed "$SEED" ${WORKER_PHASES:+--worker-phases "$WORKER_PHASES"} | tee "$RUN/client.log"
