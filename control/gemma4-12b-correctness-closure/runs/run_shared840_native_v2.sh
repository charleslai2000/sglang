#!/usr/bin/env bash
# T021.2 exact shared-840 aligned-native v2 replay, one arm per invocation.
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-hicache
VENV=/home/ubuntu/venvs/sglang-3090
SERVE=$ROOT/control/gemma4-12b-quality-qualification/runs/serve_arm.sh
ARM=${1:?a|c}; RUN=${2:?absolute durable run dir}; PORT=${3:?port}; CASES=${4:?frozen case JSON}
[[ "$ARM" == a || "$ARM" == c ]] || exit 2
mkdir -p "$RUN"; exec > >(tee -a "$RUN/wrapper.log") 2>&1
printf 'start_utc=%s\narm=%s\nrun=%s\nport=%s\ncases=%s\nmode=shared840_off_4096\ntimeout_s=32400\n' "$(date -u +%FT%TZ)" "$ARM" "$RUN" "$PORT" "$CASES" > "$RUN/intent.txt"
printf 'repo_head=%s\nmodel_sha256=%s\ncase_sha256=%s\n' "$(git -C "$ROOT" rev-parse HEAD)" "$(sha256sum /data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf | cut -d' ' -f1)" "$(sha256sum "$CASES" | cut -d' ' -f1)" >> "$RUN/intent.txt"
if [[ "$ARM" == a ]]; then printf 'kv_cache=f16\nllama_server_seed=0\n' >> "$RUN/intent.txt"; else printf 'kv_cache=fp8_e5m2\nfrozen_l1=on\n' >> "$RUN/intent.txt"; fi
printf 'thinking=off; greedy temperature=0; max_tokens=4096; stops=[Question:,<eos>]; official_strict_regex=answer is \\( ?([ABCDEFGHIJ]) \\)? (spaces omitted in actual regex)\n' >> "$RUN/intent.txt"
[[ $(python3 -c 'import json,sys; print(len(json.load(open(sys.argv[1]))["cases"]))' "$CASES") == 840 ]] || { echo 'case count must be exactly 840'; exit 2; }
flock -n /tmp/f1-r16b-gpu-exclusive.lock -c 'echo GPU_LOCK_FREE' || { echo gpu-lock-busy; exit 3; }
if pgrep -af 'llama-server|sglang.launch_server' | grep -v grep; then echo conflicting-model-service; exit 4; fi
service_pid=''
cleanup(){ rc=$?; if [[ -n "$service_pid" ]]; then kill -TERM -- -"$service_pid" 2>/dev/null || true; sleep 2; kill -KILL -- -"$service_pid" 2>/dev/null || true; wait "$service_pid" 2>/dev/null || true; fi; echo "$rc" > "$RUN/exit.txt"; echo "cleanup_utc=$(date -u +%FT%TZ) rc=$rc"; }
trap cleanup EXIT INT TERM
if [[ "$ARM" == a ]]; then PROFILE=short; else PROFILE=short; export FULL_OVERRIDE=65536 SWA_OVERRIDE=32768 KV_DTYPE=fp8_e5m2 PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True; fi
setsid timeout --signal=TERM --kill-after=30s 32400 "$SERVE" "$ARM" "$PORT" "$PROFILE" t0212-protocol-aligned-v2-shared840 >"$RUN/server.log" 2>&1 & service_pid=$!
ready=0
for _ in $(seq 1 600); do
  if curl -fsS "http://127.0.0.1:$PORT/health" >"$RUN/health.json" 2>/dev/null; then ready=1; break; fi
  kill -0 "$service_pid" 2>/dev/null || { echo service-exited-before-ready; exit 10; }
  sleep 2
done
[[ $ready == 1 ]] || { echo readiness-timeout; exit 11; }
echo "ready_utc=$(date -u +%FT%TZ)" >> "$RUN/intent.txt"
timeout --signal=TERM --kill-after=30s 30000 "$VENV/bin/python" "$ROOT/control/gemma4-12b-correctness-closure/runs/run_protocol_aligned_native_v2.py" --arm "$ARM" --port "$PORT" --cases "$CASES" --out "$RUN/results.json" --modes off --budgets 4096 | tee "$RUN/client.log"
