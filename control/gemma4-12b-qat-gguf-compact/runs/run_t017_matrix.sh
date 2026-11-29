#!/usr/bin/env bash
# T017 performance matrix for one arm, at the target pools (Full 1,146,880 /
# SWA 40,960). Cells: L1-only c1/c8/c16/c32, three-tier c8, long-context c8.
#
#   run_t017_matrix.sh <humming|humming-f16|native> <tag> [cells...]
set -Eeuo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
ARM=${1:?humming|humming-f16|native}
TAG=${2:?tag}
shift 2
CELLS=("$@")
[[ ${#CELLS[@]} -eq 0 ]] && CELLS=(c1 c8 c16 c32 tiers long)
STATUS=$HERE/../runs/t017-matrix-$ARM-$TAG.txt
: > "$STATUS"

case "$ARM" in
  humming)     ENVV=(SGLANG_GGUF_HUMMING=1) ;;
  humming-f16) ENVV=(SGLANG_GGUF_HUMMING=1 SGLANG_HUMMING_USE_F16_ACCUM=1) ;;
  native)      ENVV=(SGLANG_GGUF_HUMMING=0) ;;
  *) echo "unknown arm $ARM" >&2; exit 2 ;;
esac

run() {  # workload clients rounds tag-suffix
  local workload=$1 clients=$2 rounds=$3 suffix=$4
  echo "== $workload c$clients rounds=$rounds $(date -Is)" >> "$STATUS"
  env "${ENVV[@]}" T016_ROUNDS="$rounds" \
    bash "$HERE/run_perf_cell.sh" "$workload" "$clients" "$TAG-$suffix" >> "$STATUS" 2>&1 \
    || echo "rc=$?" >> "$STATUS"
}

for cell in "${CELLS[@]}"; do
  case "$cell" in
    c1)     run c8 1 20 c1 ;;
    c8)     run c8 8 20 c8 ;;
    c16)    run c8 16 20 c16 ;;
    c32)    run c8 32 4 c32 ;;
    tiers)  run tiers 8 6 tiers ;;
    long)   run long 8 6 long ;;
    *) echo "unknown cell $cell" >&2; exit 2 ;;
  esac
done
echo "T017_MATRIX_DONE $(date -Is)" >> "$STATUS"
