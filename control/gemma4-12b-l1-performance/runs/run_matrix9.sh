#!/usr/bin/env bash
# T020.2 A/B — fused Q6_K head vs the chunked fallback, same code, same resources.
# The only difference between the two arms is SGLANG_GGUF_FUSED_Q6K_HEAD, so a
# difference in throughput cannot come from any other change.
set -Eeuo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
DATA=/data/sglang-hicache/gemma4-12b/runs/t020
STATUS=$DATA/matrix9-status.txt
mkdir -p "$DATA"
: > "$STATUS"

run() {
  local tag=$1 port=$2 flag=$3 kind=$4 len=$5; shift 5
  printf 'CELL_START %s %s fused=%s\n' "$(date -u +%FT%TZ)" "$tag" "$flag" >> "$STATUS"
  set +e
  env PORT="$port" SGLANG_GGUF_FUSED_Q6K_HEAD="$flag" "$@" \
    bash "$HERE/run_official_cell.sh" "$kind" "$len" "$tag" >> "$DATA/$tag.driver.log" 2>&1
  local rc=$?
  set -e
  printf 'CELL_END %s %s rc=%s\n' "$(date -u +%FT%TZ)" "$tag" "$rc" >> "$STATUS"
  return 0
}

run t0202-dec1k-on    31701 1 batch   1024
run t0202-dec1k-off   31702 0 batch   1024
run t0202-serv1k-on   31703 1 serving 1024
run t0202-serv1k-off  31704 0 serving 1024

printf 'MATRIX9_DONE %s\n' "$(date -u +%FT%TZ)" >> "$STATUS"
