#!/usr/bin/env bash
set -u
run_dir=control/sglang-1.0-gemma4-12b-t007-m-gpu-endpoint-protection/runs/gpu-pressure-observed-20261217T224500Z
timeout --signal=TERM --kill-after=30s 7200s flock -n /tmp/f1-r16b-gpu-exclusive.lock \
  env PYTHONPATH=python PYTHONUNBUFFERED=1 SGLANG_EXPERIMENTAL_GPU_ENDPOINT_PROTECTION=1 \
  /home/ubuntu/venvs/sglang-v1.0-m02/bin/python -m sglang.launch_server \
  --model-path /data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf \
  --tokenizer-path /data/sglang-hicache/gemma4-12b/model \
  --served-model-name gemma4-12b --host 127.0.0.1 --port 31802 --tp-size 1 --device cuda \
  --kv-cache-dtype fp8_e5m2 --attention-backend triton --mem-fraction-static .96 \
  --max-total-tokens 1123829 --context-length 32768 --max-running-requests 32 \
  --swa-full-tokens-ratio .03641657227211613 \
  --cuda-graph-backend-decode full --cuda-graph-max-bs-decode 32 \
  --disable-prefill-cuda-graph --chunked-prefill-size 2048 --trust-remote-code \
  --load-format gguf --skip-server-warmup --enable-metrics --log-level info \
  --decode-log-interval 40 --enable-unified-memory --radix-eviction-policy joint_lru \
  >"$run_dir/server.log" 2>&1 &
timeout_pid=$!
printf '%s\n' "$timeout_pid" > "$run_dir/server-timeout.pid"
wait "$timeout_pid"
status=$?
printf '%s\n' "$status" > "$run_dir/server.exit"
exit "$status"
