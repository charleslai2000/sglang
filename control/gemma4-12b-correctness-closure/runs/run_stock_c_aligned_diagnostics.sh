#!/usr/bin/env bash
# Versioned stock-SGLang arm for exact-history T021.2 captures. The service is
# stock B (all T0xx compute optimizations off); the capture client uses the C
# endpoint/dump contract only. BF16 KV isolates compute implementation paths.
set -Eeuo pipefail
RUN=${1:?absolute run directory}
PORT=${2:-30142}
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-hicache
VENV=/home/ubuntu/venvs/sglang-3090
SERVE=$ROOT/control/gemma4-12b-quality-qualification/runs/serve_arm.sh
CLIENT=$ROOT/control/gemma4-12b-correctness-closure/runs/t0212_capture_logits.py
GEN=/data/sglang-hicache/gemma4-12b/runs/t0212/a-probe-r1/generations.json
mkdir -p "$RUN/sglang-logits" "$RUN/sglang-layers"
exec > >(tee -a "$RUN/wrapper.log") 2>&1
printf 'start=%s\narm=stock-B\nrun=%s\nport=%s\ntimeout_s=3600\nkv_dtype=bf16\nhistories=biology,chemistry,law\n' "$(date -u +%FT%TZ)" "$RUN" "$PORT" > "$RUN/intent.txt"
printf 'git=%s\nmodel_sha256=%s\n' "$(git -C "$ROOT" rev-parse HEAD)" "$(sha256sum /data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf | cut -d' ' -f1)" >> "$RUN/intent.txt"
if ! flock -n /tmp/f1-r16b-gpu-exclusive.lock -c 'echo GPU_LOCK_FREE'; then echo 'GPU lock busy' >&2; exit 3; fi
if pgrep -af 'llama-server|sglang.launch_server|llama-t0212-capture' | grep -v grep; then echo 'conflicting model service found' >&2; exit 4; fi
if ss -ltn | grep -q ":$PORT "; then echo "port $PORT already listening" >&2; exit 5; fi
export PYTHONNOUSERSITE=1 PYTHONPATH="/data/sglang-hicache/g2-quasar-runs/20261110T-g2-postrope-e5m2-quality/aot-sm86-package:$ROOT/python:/home/ubuntu/venvs/sglang-3090/lib/python3.12/site-packages:$ROOT/python/sglang/kernels/aot/python"
export LD_LIBRARY_PATH="/home/ubuntu/venvs/sglang-3090/lib/python3.12/site-packages/torch/lib:/usr/local/cuda-12.9/lib64"
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_DATASETS_OFFLINE=1 PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True KV_DTYPE=bf16
# Optional one-off GGUF dequantized FP32 linear oracle; when enabled use a
# distinct run directory/intent and eager execution (the service args below are
# otherwise unchanged). This is not a production mode or acceptance result.
export SGLANG_GGUF_EXACT_LINEAR=${SGLANG_GGUF_EXACT_LINEAR:-0}
if [[ "$SGLANG_GGUF_EXACT_LINEAR" != 0 ]]; then
  export CUDA_VISIBLE_DEVICES=${CUDA_VISIBLE_DEVICES:-0}
  export T0212_EXACT_LINEAR_RUN=1
fi
export SGLANG_T0212_LOGITS_DUMP_DIR="$RUN/sglang-logits" SGLANG_T0212_LAYER_DUMP_DIR="$RUN/sglang-layers"
export T0212_LOGITS_DUMP_DIR="$SGLANG_T0212_LOGITS_DUMP_DIR" T0212_LAYER_DUMP_DIR="$SGLANG_T0212_LAYER_DUMP_DIR"
# Set the same limited diagnostic pools as the preceding BF16-C run. These do
# not represent capacity acceptance; they only ensure the three histories fit.
export FULL_OVERRIDE=65536 SWA_OVERRIDE=16384
setsid timeout --signal=TERM --kill-after=30s 3300 "$SERVE" b "$PORT" short t0212-stock-layer-diagnostic >"$RUN/server-launch.log" 2>&1 & server_pid=$!
cleanup() { rc=$?; echo "cleanup=$(date -u +%FT%TZ) server_pid=$server_pid rc=$rc"; kill -TERM -- -"$server_pid" 2>/dev/null || true; sleep 2; kill -KILL -- -"$server_pid" 2>/dev/null || true; wait "$server_pid" 2>/dev/null || true; echo "$rc" > "$RUN/exit.txt"; }
trap cleanup EXIT INT TERM
ready=0
for _ in $(seq 1 600); do
  if curl -fsS "http://127.0.0.1:$PORT/health" >"$RUN/health.json" 2>/dev/null; then ready=1; break; fi
  kill -0 "$server_pid" 2>/dev/null || { echo 'server exited before ready'; exit 10; }
  sleep 2
done
[[ $ready == 1 ]] || { echo 'readiness timeout'; exit 11; }
echo "ready=$(date -u +%FT%TZ)" >> "$RUN/intent.txt"
timeout --signal=TERM --kill-after=30s 1200 "$VENV/bin/python" "$CLIENT" --arm c --port "$PORT" --out "$RUN/full-logits.json" --generations "$GEN" --indices 0,2,14 --prefix-lengths 17,30,5 --sglang-dump-dir "$SGLANG_T0212_LOGITS_DUMP_DIR" --sglang-layer-dump-dir "$SGLANG_T0212_LAYER_DUMP_DIR" | tee "$RUN/client.log"
printf 'client_complete=%s\n' "$(date -u +%FT%TZ)" >> "$RUN/intent.txt"
