#!/usr/bin/env bash
# T020.3 A/B — Humming b32 decode tuning (num_ctas_per_sm=2 on the M=32 bucket)
# against the untouched heuristic. Same code and resources; the only difference
# between the arms is SGLANG_HUMMING_DECODE_TUNING.
set -Eeuo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
DATA=/data/sglang-hicache/gemma4-12b/runs/t020
STATUS=$DATA/matrix11-status.txt
mkdir -p "$DATA"
: > "$STATUS"

run() {
  local tag=$1 port=$2 mode=$3 kind=$4 len=$5
  printf 'CELL_START %s %s tuning=%s\n' "$(date -u +%FT%TZ)" "$tag" "${mode:-off}" >> "$STATUS"
  set +e
  env PORT="$port" SGLANG_HUMMING_DECODE_TUNING="$mode" \
    bash "$HERE/run_official_cell.sh" "$kind" "$len" "$tag" >> "$DATA/$tag.driver.log" 2>&1
  local rc=$?
  set -e
  printf 'CELL_END %s %s rc=%s\n' "$(date -u +%FT%TZ)" "$tag" "$rc" >> "$STATUS"
  return 0
}

run t0203-dec1k-on    31801 cta2 batch   1024
run t0203-dec1k-off   31802 ""   batch   1024
run t0203-serv1k-on   31803 cta2 serving 1024
run t0203-serv1k-off  31804 ""   serving 1024

printf 'MATRIX11_DONE %s\n' "$(date -u +%FT%TZ)" >> "$STATUS"
