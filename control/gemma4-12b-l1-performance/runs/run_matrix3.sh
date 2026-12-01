#!/usr/bin/env bash
# T020 matrix 3 — the c32 service cells, after the bench_serving GGUF fix
# (`check_chat_template` no longer expands the checkpoint on the host).
set -Eeuo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
DATA=/data/sglang-hicache/gemma4-12b/runs/t020
STATUS=$DATA/matrix3-status.txt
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

run serving 64   t020-serv64 31671
run serving 1024 t020-serv1k 31672

printf 'MATRIX3_DONE %s\n' "$(date -u +%FT%TZ)" >> "$STATUS"
