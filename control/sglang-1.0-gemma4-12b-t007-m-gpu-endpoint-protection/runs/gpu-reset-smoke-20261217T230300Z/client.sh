#!/usr/bin/env bash
set -u
run_dir=control/sglang-1.0-gemma4-12b-t007-m-gpu-endpoint-protection/runs/gpu-reset-smoke-20261217T230300Z
set +e
timeout --signal=TERM --kill-after=10s 720s bash -c '
  for i in $(seq 1 360); do
    if curl --noproxy "*" -fsS --max-time 2 http://127.0.0.1:31802/health >/dev/null 2>&1; then exit 0; fi
    sleep 2
  done
  exit 124
'
ready=$?
printf 'readiness_exit=%s\n' "$ready" >"$run_dir/client.exit"
if [ "$ready" -ne 0 ]; then exit "$ready"; fi
export PYTHONPATH=python PYTHONUNBUFFERED=1
timeout --signal=TERM --kill-after=10s 600s /home/ubuntu/venvs/sglang-v1.0-m02/bin/python \
  experiments/t007-m-gpu-endpoint-protection/gpu_interleave.py \
  --output "$run_dir/interleave.json" --max-new-tokens 16 >>"$run_dir/client.log" 2>&1
status=$?
printf 'interleave_exit=%s\n' "$status" >>"$run_dir/client.exit"
exit "$status"
