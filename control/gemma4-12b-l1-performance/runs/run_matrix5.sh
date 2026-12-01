#!/usr/bin/env bash
# T020.1 matrix 5 — paired chunk-size cells on the E4B steady driver.
# Identical resource configuration (FULL=131072, SWA=40960, mf=0.94) and load;
# only --chunked-prefill-size differs, which is the variable under test.
set -Eeuo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
DATA=/data/sglang-hicache/gemma4-12b/runs/t020
STATUS=$DATA/matrix5-status.txt
mkdir -p "$DATA"
: > "$STATUS"

run() {
  local chunk=$1 tag=$2 port=$3; shift 3
  printf 'CELL_START %s chunk=%s %s\n' "$(date -u +%FT%TZ)" "$chunk" "$tag" >> "$STATUS"
  set +e
  env PORT="$port" "$@" bash "$HERE/run_steady_cell.sh" "$chunk" "$tag" >> "$DATA/$tag.driver.log" 2>&1
  local rc=$?
  set -e
  printf 'CELL_END %s chunk=%s %s rc=%s\n' "$(date -u +%FT%TZ)" "$chunk" "$tag" "$rc" >> "$STATUS"
  return 0
}

run 2048 t0201-steady-c2048 31691
run 4096 t0201-steady-c4096 31692

printf 'MATRIX5_DONE %s\n' "$(date -u +%FT%TZ)" >> "$STATUS"
