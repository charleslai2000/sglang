#!/usr/bin/env bash
set -Eeuo pipefail
ARM=${1:?a|c}; RUN=${2:?absolute artifact directory}; PORT=${3:?port}; CASES=${4:?cases json}; MODE=${5:-matrix}
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-hicache
VENV=/home/ubuntu/venvs/sglang-3090
LLAMA=/home/ubuntu/workspaces/3rdparty/llama.cpp-t021/build/bin
mkdir -p "$RUN"
exec > >(tee -a "$RUN/wrapper.log") 2>&1
printf 'start_utc=%s\narm=%s\nrun=%s\nport=%s\nmode=%s\ntimeout_s=21600\n' "$(date -u +%FT%TZ)" "$ARM" "$RUN" "$PORT" "$MODE" > "$RUN/intent.txt"
printf 'git=%s\nmodel_sha256=%s\ncase_file=%s\n' "$(git -C "$ROOT" rev-parse HEAD)" "$(sha256sum /data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf|cut -d' ' -f1)" "$CASES" >> "$RUN/intent.txt"
if ! flock -n /tmp/f1-r16b-gpu-exclusive.lock -c 'echo GPU_LOCK_FREE'; then echo GPU-lock-busy >&2; exit 3; fi
if pgrep -af 'llama-server|sglang.launch_server' | grep -v grep; then echo conflicting-service >&2; exit 4; fi
server_pid=''
cleanup(){ rc=$?; if [[ -n $server_pid ]]; then kill -TERM -- -"$server_pid" 2>/dev/null || true; sleep 2; kill -KILL -- -"$server_pid" 2>/dev/null || true; wait "$server_pid" 2>/dev/null || true; fi; echo "$rc" > "$RUN/exit.txt"; echo "cleanup_utc=$(date -u +%FT%TZ) rc=$rc"; }
trap cleanup EXIT INT TERM
if [[ "$ARM" == a ]]; then
  exec 9>/tmp/f1-r16b-gpu-exclusive.lock; flock -n 9 || exit 3
  setsid timeout --signal=TERM --kill-after=30s 20000 "$LLAMA/llama-server" -m /data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf --jinja --chat-template-kwargs '{"enable_thinking":false}' -c 8192 -np 1 -ngl 99 --cache-type-k f16 --cache-type-v f16 --host 127.0.0.1 --port "$PORT" --seed 0 --metrics --no-warmup >"$RUN/server.log" 2>&1 & server_pid=$!
else
  export FULL_OVERRIDE=65536 SWA_OVERRIDE=32768 KV_DTYPE=${KV_DTYPE:-bf16} PYTHONNOUSERSITE=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_DATASETS_OFFLINE=1 PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
  # Diagnostic service uses frozen optimized C compute, BF16 KV to keep the protocol comparison isolated from cache quantization.
  setsid timeout --signal=TERM --kill-after=30s 20000 "$ROOT/control/gemma4-12b-quality-qualification/runs/serve_arm.sh" c "$PORT" short t0212-native-protocol >"$RUN/server.log" 2>&1 & server_pid=$!
fi
ready=0
for _ in $(seq 1 600); do
  if [[ "$ARM" == a ]]; then url="http://127.0.0.1:$PORT/health"; else url="http://127.0.0.1:$PORT/health"; fi
  curl -fsS "$url" >"$RUN/health.json" 2>/dev/null && { ready=1; break; }
  kill -0 "$server_pid" 2>/dev/null || { echo service-exited; exit 10; }
  sleep 2
done
[[ $ready == 1 ]] || { echo readiness-timeout; exit 11; }
echo "ready_utc=$(date -u +%FT%TZ)" >> "$RUN/intent.txt"
if [[ "$MODE" == matrix ]]; then
  budgets=1024,4096; modes=off,on
elif [[ "$MODE" == audit136 || "$MODE" == audit32off ]]; then
  budgets=1024; modes=off
else echo "unknown MODE=$MODE" >&2; exit 2; fi
timeout --signal=TERM --kill-after=30s 18000 "$VENV/bin/python" "$ROOT/control/gemma4-12b-correctness-closure/runs/run_native_protocol_matrix.py" --arm "$ARM" --port "$PORT" --cases "$CASES" --out "$RUN/results.json" --budgets "$budgets" --modes "$modes" | tee "$RUN/client.log"
