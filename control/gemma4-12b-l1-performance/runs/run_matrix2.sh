#!/usr/bin/env bash
# T020 matrix 2 — re-run the decode cells with the corrected collection scheme
# (collection opens before the measured batch; the analyser keeps everything from
# the first decode-attention kernel) plus the 30K shared-prompt sensitivity cell.
set -Eeuo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
DATA=/data/sglang-hicache/gemma4-12b/runs/t020
STATUS=$DATA/matrix2-status.txt
mkdir -p "$DATA"
: > "$STATUS"

run() {
  local kind=$1 len=$2 tag=$3 port=$4; shift 4
  printf 'CELL_START %s %s %s %s\n' "$(date -u +%FT%TZ)" "$kind" "$len" "$tag" >> "$STATUS"
  set +e
  env PORT="$port" "$@" bash "$HERE/run_official_cell.sh" "$kind" "$len" "$tag" >> "$DATA/$tag.driver.log" 2>&1
  local rc=$?
  set -e
  printf 'CELL_END %s %s %s rc=%s\n' "$(date -u +%FT%TZ)" "$kind" "$len" "$rc" >> "$STATUS"
  return 0
}

run batch 1024  t020-dec1k        31651 BUDGET=900
run batch 8192  t020-dec8k        31652 BUDGET=1200
run batch 16384 t020-dec16k       31653 BUDGET=1500
run batch 30000 t020-dec30k       31654 BUDGET=1800
run batch 30000 t020-dec30k-shared 31655 BUDGET=1800 SHARE=1

printf 'MATRIX2_DONE %s\n' "$(date -u +%FT%TZ)" >> "$STATUS"
