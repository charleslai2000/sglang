#!/usr/bin/env bash
# T020.3 A/B — steady c32 (rotate + cached) with and without the b32 Humming
# decode tuning.
set -Eeuo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
DATA=/data/sglang-hicache/gemma4-12b/runs/t020
STATUS=$DATA/matrix12-status.txt
mkdir -p "$DATA"
: > "$STATUS"

run() {
  local tag=$1 port=$2 mode=$3
  printf 'CELL_START %s %s tuning=%s\n' "$(date -u +%FT%TZ)" "$tag" "${mode:-off}" >> "$STATUS"
  set +e
  env PORT="$port" SGLANG_HUMMING_DECODE_TUNING="$mode" \
    bash "$HERE/run_steady_cell.sh" 2048 "$tag" >> "$DATA/$tag.driver.log" 2>&1
  local rc=$?
  set -e
  printf 'CELL_END %s %s rc=%s\n' "$(date -u +%FT%TZ)" "$tag" "$rc" >> "$STATUS"
  return 0
}

run t0203-steady-c2048-on  31805 cta2
run t0203-steady-c2048-off 31806 ""

printf 'MATRIX12_DONE %s\n' "$(date -u +%FT%TZ)" >> "$STATUS"
