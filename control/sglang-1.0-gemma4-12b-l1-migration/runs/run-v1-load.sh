#!/usr/bin/env bash
# Bounded GPU qualification attempt. Owns one SGLang server and cleans it up.
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-1.0
VENV=/home/ubuntu/venvs/sglang-v1.0-m02
MODEL=/data/sglang-hicache/gemma4-12b/model
GGUF=$MODEL/gemma-4-12b-it-qat-q4_0.gguf
OUT="$ROOT/control/sglang-1.0-gemma4-12b-l1-migration/runs/load-$(date -u +%Y%m%dT%H%M%SZ)"
PORT=${PORT:-30221}
LOCK=/tmp/f1-r16b-gpu-exclusive.lock
mkdir -p "$OUT"
exec 9>"$LOCK"
if ! flock -n 9; then echo "GPU lock is busy: $LOCK" >&2; exit 75; fi
printf 'start=%s\n' "$(date -Is)" | tee "$OUT/run.txt"
printf 'lock=%s\n' "$LOCK" | tee -a "$OUT/run.txt"
printf 'gpu_snapshot=%s\n' "$(nvidia-smi --query-gpu=uuid,memory.used,memory.free,utilization.gpu --format=csv,noheader | tr '\n' ';')" | tee -a "$OUT/run.txt"
printf 'port_snapshot=%s\n' "$(ss -ltnp | grep -E ':(300|301|302)[0-9][0-9] ' || true)" | tee -a "$OUT/run.txt"
printf 'command=python -m sglang.launch_server --model-path %s --tokenizer-path %s --served-model-name gemma4-12b --host 127.0.0.1 --port %s --tp-size 1 --device cuda --kv-cache-dtype fp8_e5m2 --attention-backend triton --mem-fraction-static 0.90 --max-total-tokens 32768 --chunked-prefill-size 4096 --trust-remote-code --load-format gguf\n' "$GGUF" "$MODEL" "$PORT" | tee -a "$OUT/run.txt"
cd "$ROOT"
export PYTHONPATH="$ROOT/python${PYTHONPATH:+:$PYTHONPATH}"
export SGLANG_GGUF_HUMMING=0
export SGLANG_FA2_RAGGED_EXTEND=0
set +e
timeout --signal=TERM --kill-after=20s 900s "$VENV/bin/python" -m sglang.launch_server \
  --model-path "$GGUF" --tokenizer-path "$MODEL" --served-model-name gemma4-12b \
  --host 127.0.0.1 --port "$PORT" --tp-size 1 --device cuda \
  --kv-cache-dtype fp8_e5m2 --attention-backend triton \
  --mem-fraction-static 0.90 --max-total-tokens 32768 --chunked-prefill-size 4096 \
  --trust-remote-code --load-format gguf --skip-server-warmup >"$OUT/server.log" 2>&1 &
server_pid=$!
printf 'server_pid=%s\n' "$server_pid" | tee -a "$OUT/run.txt"
cleanup() { kill -TERM -- -"$server_pid" 2>/dev/null || kill -TERM "$server_pid" 2>/dev/null; wait "$server_pid" 2>/dev/null; }
trap cleanup EXIT INT TERM
# Bounded readiness poll (120s) for this finite client action.
ready=0
for i in $(seq 1 120); do
  if curl -fsS "http://127.0.0.1:$PORT/health_generate" >"$OUT/health.json" 2>/dev/null; then ready=1; break; fi
  if ! kill -0 "$server_pid" 2>/dev/null; then break
  fi
  sleep 1
done
if (( ready )); then
  curl -fsS "http://127.0.0.1:$PORT/generate" -H 'Content-Type: application/json' \
    -d '{"text":"The capital of France is","sampling_params":{"max_new_tokens":8,"temperature":0}}' \
    >"$OUT/completion.json" 2>"$OUT/client.err"
  client_rc=$?
else
  client_rc=124
fi
printf 'client_rc=%s\nend=%s\n' "$client_rc" "$(date -Is)" | tee -a "$OUT/run.txt"
exit "$client_rc"
