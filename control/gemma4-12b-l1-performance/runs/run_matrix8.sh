#!/usr/bin/env bash
# T020.1 matrix 8 — the capacity trade the Goal allows: FULL -> SWA.
# The cold c32 cells show the sliding pool saturating (usage 0.97-1.00) with only
# 2-3 requests able to prefill at once, because 32 decoding requests hold their
# 1,024-token windows out of a 40,960-token pool. FULL is over-provisioned for
# this workload (131,072 pinned vs 40,960 needed), so the pair below moves that
# capacity into the SWA pool and measures the effect at both chunk sizes.
set -Eeuo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
DATA=/data/sglang-hicache/gemma4-12b/runs/t020
STATUS=$DATA/matrix8-status.txt
mkdir -p "$DATA"
: > "$STATUS"

run() {
  local tag=$1 port=$2 chunk=$3; shift 3
  printf 'CELL_START %s %s chunk=%s\n' "$(date -u +%FT%TZ)" "$tag" "$chunk" >> "$STATUS"
  set +e
  env PORT="$port" CHUNK_OVERRIDE="$chunk" FULL_OVERRIDE=81920 SWA_OVERRIDE=65536 "$@" \
    bash "$HERE/run_official_cell.sh" serving 1024 "$tag" >> "$DATA/$tag.driver.log" 2>&1
  local rc=$?
  set -e
  printf 'CELL_END %s %s rc=%s\n' "$(date -u +%FT%TZ)" "$tag" "$rc" >> "$STATUS"
  return 0
}

run t020-serv1k-cold-swap-c4096 31697 4096 SERV_DATASET=random
run t020-serv1k-cold-swap-c2048 31698 2048 SERV_DATASET=random

printf 'MATRIX8_DONE %s\n' "$(date -u +%FT%TZ)" >> "$STATUS"
