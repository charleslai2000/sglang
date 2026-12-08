#!/usr/bin/env bash
set -Eeuo pipefail
OUT=/data/sglang-hicache/gemma4-12b/runs/controlled-B-20261208T101000Z MODE=B KV=fp8_e5m2 PORT=30234
while ! flock -n /tmp/f1-r16b-gpu-exclusive.lock -c true 2>/dev/null; do sleep 5; done
MODE=B KV=fp8_e5m2 PORT=30234 control/sglang-1.0-gemma4-12b-l1-migration/runs/run-controlled-logits.sh
