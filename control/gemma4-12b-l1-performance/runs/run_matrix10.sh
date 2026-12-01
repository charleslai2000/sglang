#!/usr/bin/env bash
# T020.2 A/B on the E4B steady driver (rotate + cached), fused head on vs off.
set -Eeuo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
DATA=/data/sglang-hicache/gemma4-12b/runs/t020
STATUS=$DATA/matrix10-status.txt
mkdir -p "$DATA"
: > "$STATUS"

run() {
  local tag=$1 port=$2 flag=$3; shift 3
  printf 'CELL_START %s %s fused=%s\n' "$(date -u +%FT%TZ)" "$tag" "$flag" >> "$STATUS"
  set +e
  env PORT="$port" SGLANG_GGUF_FUSED_Q6K_HEAD="$flag" "$@" \
    bash "$HERE/run_steady_cell.sh" 2048 "$tag" >> "$DATA/$tag.driver.log" 2>&1
  local rc=$?
  set -e
  printf 'CELL_END %s %s rc=%s\n' "$(date -u +%FT%TZ)" "$tag" "$rc" >> "$STATUS"
  return 0
}

run t0202-steady-c2048-on  31705 1
run t0202-steady-c2048-off 31706 0

printf 'MATRIX10_DONE %s\n' "$(date -u +%FT%TZ)" >> "$STATUS"
