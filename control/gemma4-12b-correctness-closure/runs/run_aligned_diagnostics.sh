#!/usr/bin/env bash
set -Eeuo pipefail
ARM=${1:?a|c}; RUN=${2:?run dir}; PORT=${3:-30133}
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-hicache
LLAMA=/home/ubuntu/workspaces/3rdparty/llama.cpp-t021/build/bin
MODEL=/data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf
VENV=/home/ubuntu/venvs/sglang-3090
mkdir -p "$RUN"; exec > >(tee -a "$RUN/wrapper.log") 2>&1
printf 'start=%s\narm=%s\nrun=%s\nport=%s\ntimeout_s=3600\n' "$(date -u +%FT%TZ)" "$ARM" "$RUN" "$PORT" > "$RUN/intent.txt"
printf 'git=%s\nmodel_sha256=%s\n' "$(git -C "$ROOT" rev-parse HEAD)" "$(sha256sum "$MODEL"|cut -d' ' -f1)" >> "$RUN/intent.txt"
if ! flock -n /tmp/f1-r16b-gpu-exclusive.lock -c 'echo GPU_LOCK_FREE'; then echo 'GPU lock is busy' >&2; exit 4; fi
if pgrep -af 'llama-server|sglang.launch_server|llama-t0212-capture' | grep -v grep; then echo conflicting service >&2; exit 3; fi
if [[ $ARM == a ]]; then exec 9>/tmp/f1-r16b-gpu-exclusive.lock; flock -n 9 || exit 4; fi
server_pid=''
cleanup() { rc=$?; if [[ -n $server_pid ]]; then kill -TERM -- -"$server_pid" 2>/dev/null || true; sleep 2; kill -KILL -- -"$server_pid" 2>/dev/null || true; wait "$server_pid" 2>/dev/null || true; fi; echo "$rc" > "$RUN/exit.txt"; }
trap cleanup EXIT INT TERM
if [[ $ARM == c ]]; then
  export KV_DTYPE=${KV_DTYPE:-fp8_e5m2}
  export SGLANG_T0212_LOGITS_DUMP_DIR="$RUN/sglang-logits" SGLANG_T0212_LAYER_DUMP_DIR="$RUN/sglang-layers"
  export T0212_LOGITS_DUMP_DIR="$SGLANG_T0212_LOGITS_DUMP_DIR" T0212_LAYER_DUMP_DIR="$SGLANG_T0212_LAYER_DUMP_DIR"
  export PYTHONNOUSERSITE=1
  export PYTHONPATH="/data/sglang-hicache/g2-quasar-runs/20261110T-g2-postrope-e5m2-quality/aot-sm86-package:$ROOT/python:/home/ubuntu/venvs/sglang-3090/lib/python3.12/site-packages:$ROOT/python/sglang/kernels/aot/python"
  export LD_LIBRARY_PATH="/home/ubuntu/venvs/sglang-3090/lib/python3.12/site-packages/torch/lib:/usr/local/cuda-12.9/lib64"
  export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_DATASETS_OFFLINE=1 PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
  cp "$ROOT/control/gemma4-12b-quality-qualification/runs/serve_arm.sh" "$RUN/serve_arm.sh"; sed -i "s#^DATA=.*#DATA=$RUN/service#" "$RUN/serve_arm.sh"
  setsid timeout --signal=TERM --kill-after=30s 3300 "$RUN/serve_arm.sh" c "$PORT" short t0212-logits >"$RUN/server-launch.log" 2>&1 & server_pid=$!
  ready=0
  for _ in $(seq 1 600); do curl -fsS "http://127.0.0.1:$PORT/health" >"$RUN/health.json" 2>/dev/null && { ready=1; break; }; kill -0 "$server_pid" 2>/dev/null || { echo server-exited; exit 10; }; sleep 2; done
  [[ $ready == 1 ]] || { echo readiness-timeout; exit 11; }
  echo "ready=$(date -u +%FT%TZ)" >> "$RUN/intent.txt"
  timeout --signal=TERM --kill-after=30s 1200 "$VENV/bin/python" "$ROOT/control/gemma4-12b-correctness-closure/runs/t0212_capture_logits.py" --arm c --port "$PORT" --out "$RUN/full-logits.json" --generations /data/sglang-hicache/gemma4-12b/runs/t0212/a-probe-r1/generations.json --indices 0,2,14 --prefix-lengths 17,30,5 --sglang-dump-dir "$T0212_LOGITS_DUMP_DIR" --sglang-layer-dump-dir "$T0212_LAYER_DUMP_DIR" | tee "$RUN/client.log"
else
  echo 'GPU lock held for offline llama capture binary sequence'
  histories=/data/sglang-hicache/gemma4-12b/runs/t0212/aligned-histories
  for idx in 0 2 14; do
    python3 - "$histories/history-$idx.json" "$RUN/prompt-$idx.txt" <<'PY'
import json,sys
x=json.load(open(sys.argv[1]));open(sys.argv[2],'w').write(' '.join(map(str,x['token_ids'])))
PY
    timeout --signal=TERM --kill-after=30s 900 "$LLAMA/llama-t0212-capture" -m "$MODEL" -p "$(cat "$RUN/prompt-$idx.txt")" -c 32768 -b 16384 -ub 512 -ngl 99 --flash-attn on --logits-output-dir "$RUN/llama-$idx.bin" >"$RUN/llama-$idx.log" 2>&1
    echo "captured index=$idx"
  done
fi
