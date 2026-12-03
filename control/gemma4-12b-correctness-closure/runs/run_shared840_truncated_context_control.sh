#!/usr/bin/env bash
# T021.2 C-only shared-840 control that reproduces lm-eval's 1023-ID left truncation.
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-hicache
VENV=/home/ubuntu/venvs/sglang-3090
SERVE=$ROOT/control/gemma4-12b-quality-qualification/runs/serve_arm.sh
ARM=c; RUN=${1:?absolute durable run dir}; PORT=${2:?port}; CASES=${3:?frozen fixture}
mkdir -p "$RUN"; exec > >(tee -a "$RUN/wrapper.log") 2>&1
printf 'start_utc=%s\narm=c\nrun=%s\nport=%s\ncases=%s\ntimeout_s=32400\nmode=OFF budget=4096 left_truncate_prompt=1023\n' "$(date -u +%FT%TZ)" "$RUN" "$PORT" "$CASES" > "$RUN/intent.txt"
printf 'repo_head=%s\nmodel_sha256=%s\ncase_sha256=%s\n' "$(git -C "$ROOT" rev-parse HEAD)" "$(sha256sum /data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf | cut -d' ' -f1)" "$(sha256sum "$CASES" | cut -d' ' -f1)" >> "$RUN/intent.txt"
printf 'thinking=off; greedy temperature=0; max_tokens=4096; stops=[Question:,<eos>]; C production FP8 E5M2 + frozen L1\n' >> "$RUN/intent.txt"
[[ $(python3 -c 'import json,sys; print(len(json.load(open(sys.argv[1]))["cases"]))' "$CASES") == 840 ]] || { echo 'case count must be 840'; exit 2; }
flock -n /tmp/f1-r16b-gpu-exclusive.lock -c 'echo GPU_LOCK_FREE' || { echo gpu-lock-busy; exit 3; }
if pgrep -af 'llama-server|sglang.launch_server' | grep -v grep; then echo conflicting-model-service; exit 4; fi
service_pid=''
cleanup(){ rc=$?; if [[ -n "$service_pid" ]]; then kill -TERM -- -"$service_pid" 2>/dev/null || true; sleep 2; kill -KILL -- -"$service_pid" 2>/dev/null || true; wait "$service_pid" 2>/dev/null || true; fi; echo "$rc" > "$RUN/exit.txt"; echo "cleanup_utc=$(date -u +%FT%TZ) rc=$rc"; }
trap cleanup EXIT INT TERM
export FULL_OVERRIDE=65536 SWA_OVERRIDE=32768 KV_DTYPE=fp8_e5m2 PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
setsid timeout --signal=TERM --kill-after=30s 32400 "$SERVE" c "$PORT" short t0212-shared840-truncated-context-control >"$RUN/server.log" 2>&1 & service_pid=$!
ready=0
for _ in $(seq 1 600); do
  if curl -fsS "http://127.0.0.1:$PORT/health" >"$RUN/health.json" 2>/dev/null; then ready=1; break; fi
  kill -0 "$service_pid" 2>/dev/null || { echo service-exited-before-ready; exit 10; }
  sleep 2
done
[[ $ready == 1 ]] || { echo readiness-timeout; exit 11; }
echo "ready_utc=$(date -u +%FT%TZ)" >> "$RUN/intent.txt"
timeout --signal=TERM --kill-after=30s 30000 "$VENV/bin/python" "$ROOT/control/gemma4-12b-correctness-closure/runs/run_protocol_aligned_native_v2.py" --arm c --port "$PORT" --cases "$CASES" --out "$RUN/results.json" --modes off --budgets 4096 --left-truncate-prompt 1023 | tee "$RUN/client.log"
