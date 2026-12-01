#!/usr/bin/env bash
# T020 matrix 4 — the two cold-input c32 service cells that complete the 2x2
# {cold, all-hot} x {64, 1024} design. The all-hot cells already exist
# (t020-serv64, t020-serv1k) and are not repeated.
set -Eeuo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
DATA=/data/sglang-hicache/gemma4-12b/runs/t020
STATUS=$DATA/matrix4-status.txt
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

run serving 64   t020-serv64-cold 31681 SERV_DATASET=random
run serving 1024 t020-serv1k-cold 31682 SERV_DATASET=random

printf 'MATRIX4_DONE %s\n' "$(date -u +%FT%TZ)" >> "$STATUS"
