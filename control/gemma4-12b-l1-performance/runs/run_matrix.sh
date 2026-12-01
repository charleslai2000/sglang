#!/usr/bin/env bash
# T020 matrix — L1-only, official clients, sequential under the GPU lock.
#
# Primary cells use 32 DISTINCT random prompts (32 distinct KV contexts, the
# harder decode load); the two `shared` cells repeat the same prompt so the
# prefix cache is hot, which isolates the effect of KV locality on decode.
set -Eeuo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
DATA=/data/sglang-hicache/gemma4-12b/runs/t020
STATUS=$DATA/matrix-status.txt
mkdir -p "$DATA"
: > "$STATUS"

run() {  # kind len tag port [env overrides...]
  local kind=$1 len=$2 tag=$3 port=$4; shift 4
  printf 'CELL_START %s %s %s %s\n' "$(date -u +%FT%TZ)" "$kind" "$len" "$tag" >> "$STATUS"
  set +e
  env PORT="$port" "$@" bash "$HERE/run_official_cell.sh" "$kind" "$len" "$tag" >> "$DATA/$tag.driver.log" 2>&1
  local rc=$?
  set -e
  printf 'CELL_END %s %s %s rc=%s\n' "$(date -u +%FT%TZ)" "$kind" "$len" "$rc" >> "$STATUS"
  return 0
}

run batch   1024   t020-dec1k        31641 BUDGET=1500
run batch   8192   t020-dec8k        31642 BUDGET=1800
run batch   16384  t020-dec16k       31643 BUDGET=1800
run batch   30000  t020-dec30k       31644 BUDGET=2400
run serving 64     t020-serv64       31645 BUDGET=3000 NPROMPT=320
run serving 1024   t020-serv1k       31646 BUDGET=3000 NPROMPT=320
run batch   1024   t020-dec1k-shared 31647 BUDGET=1500 SHARE=1
run batch   30000  t020-dec30k-shared 31648 BUDGET=2400 SHARE=1

printf 'MATRIX_DONE %s\n' "$(date -u +%FT%TZ)" >> "$STATUS"
