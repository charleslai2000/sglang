#!/usr/bin/env bash
# Sequential 12B performance matrix on the frozen harness.
#   run_matrix.sh <tag>
# Cells: L1-only c1 / c8 / c16 / c32, three-tier c8, long-context c8.
set -Eeuo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
TAG=${1:?tag}
STATUS=$HERE/../runs/matrix-$TAG.txt
: > "$STATUS"
run() {  # workload clients tag
  echo "== $1 c$2 $(date -Is)" >> "$STATUS"
  bash "$HERE/run_perf_cell.sh" "$1" "$2" "$TAG" >> "$STATUS" 2>&1 || echo "rc=$?" >> "$STATUS"
}
run c8 1
run c8 8
run c8 16
run c8 32
run tiers 8
run long 8
echo "MATRIX_DONE $(date -Is)" >> "$STATUS"
