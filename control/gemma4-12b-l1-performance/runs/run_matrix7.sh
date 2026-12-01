#!/usr/bin/env bash
# T020.1 matrix 7 — the official-client chunk pair at c32.
# The 2,048 cells already exist (t020-serv1k hot, t020-serv1k-cold); these are the
# 4,096 counterparts with the same pools (FULL=131072, SWA=40960) and load
# (320 requests, request-rate inf, 256 output tokens). Only the chunk differs.
set -Eeuo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
DATA=/data/sglang-hicache/gemma4-12b/runs/t020
STATUS=$DATA/matrix7-status.txt
mkdir -p "$DATA"
: > "$STATUS"

run() {
  local tag=$1 port=$2; shift 2
  printf 'CELL_START %s %s\n' "$(date -u +%FT%TZ)" "$tag" >> "$STATUS"
  set +e
  env PORT="$port" CHUNK_OVERRIDE=4096 "$@" bash "$HERE/run_official_cell.sh" serving 1024 "$tag" >> "$DATA/$tag.driver.log" 2>&1
  local rc=$?
  set -e
  printf 'CELL_END %s %s rc=%s\n' "$(date -u +%FT%TZ)" "$tag" "$rc" >> "$STATUS"
  return 0
}

run t020-serv1k-c4096      31695
run t020-serv1k-cold-c4096 31696 SERV_DATASET=random

printf 'MATRIX7_DONE %s\n' "$(date -u +%FT%TZ)" >> "$STATUS"
