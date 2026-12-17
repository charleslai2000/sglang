#!/usr/bin/env bash
set -u
run_dir=control/sglang-1.0-gemma4-12b-t007-m-gpu-endpoint-protection/runs/endpoint-chain-20261217T213606Z
set +e
timeout --signal=TERM --kill-after=10s 900s bash -c '
  for i in $(seq 1 240); do
    if curl --noproxy "*" -fsS --max-time 2 http://127.0.0.1:31802/health >/dev/null; then exit 0; fi
    sleep 2
  done
  exit 124
'
ready=$?
printf 'readiness_exit=%s\n' "$ready" >"$run_dir/client.exit"
if [ "$ready" -ne 0 ]; then exit "$ready"; fi
set -o pipefail
timeout --signal=TERM --kill-after=10s 600s env PYTHONPATH=python PYTHONUNBUFFERED=1 \
  /home/ubuntu/venvs/sglang-v1.0-m02/bin/python experiments/t007-m-gpu-endpoint-protection/gpu_smoke.py \
  --continue-after-divergence --output "$run_dir/chain.json" >>"$run_dir/client.log" 2>&1
status=$?
printf 'client_exit=%s\n' "$status" >>"$run_dir/client.exit"
exit "$status"
