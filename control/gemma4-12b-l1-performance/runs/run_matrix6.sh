#!/usr/bin/env bash
# T020.1 matrix 6 — the clean chunk-size pair.
# Same resources in both cells (FULL=131072, SWA=49152, mf=0.94) and the E4B
# default 256-token rotation, so the only difference is --chunked-prefill-size.
# Matrix 5 (1,024-token rotation, SWA=40960) over-subscribed the sliding pool and
# is kept as the stress artefact, not as the comparison.
set -Eeuo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
DATA=/data/sglang-hicache/gemma4-12b/runs/t020
STATUS=$DATA/matrix6-status.txt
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

run 2048 t0201-steady2-c2048 31693
run 4096 t0201-steady2-c4096 31694

printf 'MATRIX6_DONE %s\n' "$(date -u +%FT%TZ)" >> "$STATUS"
