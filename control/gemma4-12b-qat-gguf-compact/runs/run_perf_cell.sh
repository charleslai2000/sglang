#!/usr/bin/env bash
# One 12B performance cell on the frozen t007 harness (same workload defaults as
# the E4B stage, so the numbers are comparable in method).
#
#   run_perf_cell.sh <c8|tiers|long> <clients> <tag>
#
# L1-only cells use T007_HICACHE_MODE=off; tiers/long use the production
# three-tier argv. The GPU lock is taken by the harness.
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-hicache
HERE=$(cd "$(dirname "$0")" && pwd)
WRAP=$ROOT/control/gemma4-rtx3090-throughput-scheduling/runs/t007_c8_profile.sh
ARGV=$HERE/argv-12b.txt

WORKLOAD=${1:?c8|tiers|long}
CLIENTS=${2:?clients}
TAG=${3:?tag}
DIR=$HERE/../runs/cells/$WORKLOAD-c$CLIENTS-$TAG
rm -rf "$DIR"; mkdir -p "$DIR"
printf 'workload=%s clients=%s tag=%s argv=%s\n' "$WORKLOAD" "$CLIENTS" "$TAG" "$ARGV" > "$DIR/intent.txt"

ENVV=(T007_OUT="$DIR" T007_WINDOW_SECONDS=0 T007_CHUNK=2048
      T007_BENCH_TAG="T016-$WORKLOAD-c$CLIENTS-$TAG"
      T007_BASELINE_ARGV="$ARGV"
      T007_DATA=/data/sglang-hicache/gemma4-12b
      T007_MODEL=/data/sglang-hicache/gemma4-12b/model
      T007_WEIGHT_FILE=/data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf
      T007_WEIGHT_SHA=93567e57a8fe10b23569b9d9ec38cd005deedf71e29477c421a4b83f418a538b
      T007_BENCH_CLIENTS="$CLIENTS"
      T007_SWA_POOL_TOKENS="${T019_SWA_POOL_TOKENS:-40960}"
      SGLANG_GGUF_HUMMING="${SGLANG_GGUF_HUMMING:-1}")
if [[ -n ${T016_ROUNDS:-} ]]; then ENVV+=(T007_BENCH_ROUNDS="$T016_ROUNDS"); fi
case "$WORKLOAD" in
  c8)    MODE=off ;;
  tiers) MODE=on ;;
  long)  MODE=on
         ENVV+=(T007_BENCH_REQ_LEN=5000 T007_BENCH_OUT_LEN=256 T007_BENCH_MAXPAR=64) ;;
  *) echo "unknown workload $WORKLOAD" >&2; exit 2 ;;
esac
# T019_TIER=l1|l2|l3 pairs the same workload across the three residency tiers:
# L1 only (hierarchical cache off), L1+L2 (no storage backend), L1+L2+L3.
case "${T019_TIER:-}" in
  "")  ;;
  l1)  MODE=off ;;
  l2)  MODE=l2 ;;
  l3)  MODE=on ;;
  *) echo "invalid T019_TIER=${T019_TIER} (l1|l2|l3)" >&2; exit 2 ;;
esac
ENVV+=(T007_HICACHE_MODE="$MODE")
printf 'tier=%s hicache_mode=%s\n' "${T019_TIER:-default}" "$MODE" >> "$DIR/intent.txt"

set +e
env "${ENVV[@]}" bash "$WRAP" > "$DIR.log" 2>&1
rc=$?
set -e
SUMMARY=$( { cat "$DIR/official-summary.txt" 2>/dev/null || echo MISSING; } | tr '\n' ' ' | sed 's/[[:space:]]*$//')
printf 'cell=%s rc=%s summary=%s\n' "$DIR" "$rc" "$SUMMARY" >> "$HERE/cell-status.txt"
rm -rf "$DIR/l3-extent"
exit $rc
