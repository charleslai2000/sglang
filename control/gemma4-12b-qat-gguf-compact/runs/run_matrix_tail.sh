#!/usr/bin/env bash
# Tail of the 12B matrix: the cells that do not fit the frozen 20-round default at
# this model's throughput. Rounds are reduced (and recorded in the report); the
# reported number is steady-state official TPS, not a round-count artefact.
set -Eeuo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
TAG=${1:?tag}
STATUS=$HERE/../runs/matrix-$TAG.txt
: > "$STATUS"
run() {  # workload clients rounds tag
  echo "== $1 c$2 rounds=$3 $(date -Is)" >> "$STATUS"
  T016_ROUNDS=$3 bash "$HERE/run_perf_cell.sh" "$1" "$2" "$TAG" >> "$STATUS" 2>&1 || echo "rc=$?" >> "$STATUS"
}
run c8 32 4
run tiers 8 6
run long 8 6
echo "TAIL_MATRIX_DONE $(date -Is)" >> "$STATUS"
