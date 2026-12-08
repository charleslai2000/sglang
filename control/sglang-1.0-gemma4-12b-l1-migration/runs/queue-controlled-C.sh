#!/usr/bin/env bash
set -Eeuo pipefail
while ! flock -n /tmp/f1-r16b-gpu-exclusive.lock -c true 2>/dev/null; do sleep 5; done
OUT=/data/sglang-hicache/gemma4-12b/runs/controlled-C-20261208T092000Z MODE=C KV=bf16 PORT=30233 exec control/sglang-1.0-gemma4-12b-l1-migration/runs/run-controlled-logits.sh
