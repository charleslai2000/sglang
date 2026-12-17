#!/usr/bin/env bash
set -u
run_dir=control/sglang-1.0-gemma4-12b-t007-m-gpu-endpoint-protection/runs/gpu-pressure-observed-20261217T224500Z
set +e
timeout --signal=TERM --kill-after=30s 7200s bash -c '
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
  --output "$run_dir/interleave.json" --max-new-tokens 64 >>"$run_dir/client.log" 2>&1
interleave_status=$?
printf 'interleave_exit=%s\n' "$interleave_status" >>"$run_dir/client.exit"
if [ "$interleave_status" -ne 0 ]; then exit "$interleave_status"; fi
timeout --signal=TERM --kill-after=30s 7200s /home/ubuntu/venvs/sglang-v1.0-m02/bin/python \
  experiments/t007-m-gpu-endpoint-protection/gpu_short_pressure.py \
  --output "$run_dir/pressure.json" --requests 80 --condition both >>"$run_dir/client.log" 2>&1
pressure_status=$?
printf 'pressure_exit=%s\n' "$pressure_status" >>"$run_dir/client.exit"
exit "$pressure_status"
