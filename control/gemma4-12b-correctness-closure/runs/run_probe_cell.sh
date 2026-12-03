#!/usr/bin/env bash
set -Eeuo pipefail
ARM=${1:?a|c}
RUN=${2:?absolute output directory}
PORT=${3:-30131}
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-hicache
SERVE=$ROOT/control/gemma4-12b-quality-qualification/runs/serve_arm.sh
CLIENT=$ROOT/control/gemma4-12b-correctness-closure/runs/t0212_probe_client.py
VENV=/home/ubuntu/venvs/sglang-3090
mkdir -p "$RUN"
if [[ -n ${T0212_LOGITS_DUMP_DIR:-} ]]; then
  export SGLANG_T0212_LOGITS_DUMP_DIR
  mkdir -p "$SGLANG_T0212_LOGITS_DUMP_DIR"
fi
exec > >(tee -a "$RUN/wrapper.log") 2>&1
printf 'start_utc=%s\narm=%s\nrun=%s\nport=%s\ntimeout_s=3600\n' "$(date -u +%FT%TZ)" "$ARM" "$RUN" "$PORT" | tee "$RUN/intent.txt"
printf 'git=%s\nmodel_sha256=%s\n' "$(git -C "$ROOT" rev-parse HEAD)" "$(sha256sum /data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf | cut -d' ' -f1)" >> "$RUN/intent.txt"
if ! flock -n /tmp/f1-r16b-gpu-exclusive.lock -c 'echo GPU_LOCK_FREE'; then echo 'GPU lock is busy' >&2; exit 3; fi
if pgrep -af 'llama-server|sglang.launch_server' | grep -v grep; then echo 'Conflicting model service found' >&2; exit 4; fi
setsid timeout --signal=TERM --kill-after=30s 3300 "$SERVE" "$ARM" "$PORT" short t0212-probe >"$RUN/server-launch.log" 2>&1 &
server_pid=$!
cleanup() { rc=$?; echo "cleanup_utc=$(date -u +%FT%TZ) server_pid=$server_pid rc=$rc"; kill -TERM -- -"$server_pid" 2>/dev/null || true; sleep 2; kill -KILL -- -"$server_pid" 2>/dev/null || true; wait "$server_pid" 2>/dev/null || true; echo "$rc" >"$RUN/exit.txt"; }
trap cleanup EXIT INT TERM
ready=0
for _ in $(seq 1 600); do
  if curl -fsS "http://127.0.0.1:$PORT/health" >"$RUN/health.json" 2>/dev/null; then ready=1; break; fi
  kill -0 "$server_pid" 2>/dev/null || { echo 'server exited before ready'; exit 10; }
  sleep 2
done
[ "$ready" = 1 ] || { echo 'service readiness deadline exceeded'; exit 11; }
echo "ready_utc=$(date -u +%FT%TZ)" | tee -a "$RUN/intent.txt"
timeout --signal=TERM --kill-after=30s 1200 "$VENV/bin/python" "$CLIENT" --arm "$ARM" --port "$PORT" --out "$RUN/generations.json" --limit 16 | tee "$RUN/client.log"
echo "client_complete_utc=$(date -u +%FT%TZ)"
