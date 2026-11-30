#!/usr/bin/env bash
# T019.2 item 5: paired L1 / L1+L2 / L1+L2+L3 cells on the two frozen workloads.
#
#   run-tier-cells.sh <outdir>
#
# Six cells, sequential (the GPU is exclusive), each one a full service lifecycle
# owned by t007_c8_profile.sh, which takes and releases the GPU lock per cell.
# Same argv (argv-12b.txt), same seed, same workload; only the residency tier
# differs. Every cell gets a bounded timeout and a durable directory, and the
# driver records the command, start time and expected completion condition before launch.
#
# Tiers: l1 = hierarchical cache off; l2 = hierarchical cache on with no storage
# backend (the wrapper strips it); l3 = production three-tier argv.
set -Eeuo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
RUNS=$(cd "$HERE/.." && pwd)
OUT=${1:?usage: run-tier-cells.sh <outdir>}
CELL_TIMEOUT=${CELL_TIMEOUT:-9000}
mkdir -p "$OUT"

cat > "$OUT/intent.txt" <<'EOF'
task=T019.2 item 5
purpose=paired L1 / L1+L2 / L1+L2+L3 cells on C-8 40 clients x 20 rounds and on the T010 long-context workload,
        run after items 1-4 were accepted (restore exactness proven at the KV level, residual gap shown to be mixed
        chunk-shape numerics)
driver=control/gemma4-12b-qat-gguf-compact/runs/t0192/run-tier-cells.sh
cell_runner=control/gemma4-12b-qat-gguf-compact/runs/run_perf_cell.sh  (T019_TIER selects the tier)
argv=control/gemma4-12b-qat-gguf-compact/runs/argv-12b.txt  (production: SWA 40960, Full 1146880 cap, write_back,
     hicache-size 8 GiB, extent backend)
workloads=c8: bench_multiturn 40 clients x 20 rounds, 1024/256, chunked prefill 2048 (matches T019.1's C-8 40x20)
          long: T010 long-context shape (request 5000, output 256, maxpar 64, chunked prefill 2048), 96 clients.
                T010 itself used 6 rounds (36.5K final context); the 12B production cell serves 32,767, so the
                adapter uses 5 rounds (5000x6 + 256x5 = 31.3K) and keeps T010's 96-client working set, which still
                exceeds L1+L2 geometry. The driver refuses rounds whose final context would not fit.
pairing=same argv, same seed (42), same workload; ONLY the residency tier differs; fresh extent dir per L3 cell
acceptance=every cell completes 100% of requests with 0 failures at the production SWA floor and Full capacity;
           TPS and reuse accounting are compared across tiers; no cell may change pool sizes, memory fraction or
           workload to improve a number
completion_condition=all six cells have official-summary.txt with failed=0 and the driver writes DONE
EOF
printf 'driver=%s\nstarted_at=%s\ndriver_pid=%s\ncell_timeout_s=%s\n' "$0" "$(date -u +%FT%TZ)" "$$" "$CELL_TIMEOUT" > "$OUT/driver.txt"

run_cell() {
  local workload=$1 clients=$2 tag=$3 tier=$4 rounds=${5:-}
  local cell="$RUNS/cells/${workload}-c${clients}-${tag}"
  if [[ -n $rounds ]]; then
    export T016_ROUNDS="$rounds"
  else
    unset T016_ROUNDS || true
  fi
  printf 'cell=%s tier=%s rounds=%s begin=%s\n' "$cell" "$tier" "${rounds:-default}" \
    "$(date -u +%FT%TZ)" >> "$OUT/progress.txt"
  set +e
  T019_TIER="$tier" timeout -k 120 "$CELL_TIMEOUT" \
    bash "$RUNS/run_perf_cell.sh" "$workload" "$clients" "$tag" >> "$OUT/driver.log" 2>&1
  local rc=$?
  set -e
  printf 'cell=%s tier=%s rc=%s end=%s summary=%s\n' "$cell" "$tier" "$rc" \
    "$(date -u +%FT%TZ)" "$(tr '\n' ' ' < "$cell/official-summary.txt" 2>/dev/null || echo MISSING)" \
    >> "$OUT/progress.txt"
  return 0
}

# C-8: 40 clients x 20 rounds (800 requests), the T019.1 acceptance workload.
run_cell c8   40 t0192-c8x40-l1 l1
run_cell c8   40 t0192-c8x40-l2 l2
run_cell c8   40 t0192-c8x40-l3 l3
# T010 long-context shape. Refuse a round count whose final context would not fit the served context.
LONG_ROUNDS=5
LONG_FINAL=$(( 5000 * (LONG_ROUNDS + 1) + 256 * LONG_ROUNDS ))
if (( LONG_FINAL > 32767 )); then
  echo "long-context adapter needs $LONG_FINAL tokens but the cell serves 32767" >&2
  exit 2
fi
run_cell long 96 t0192-long-l1 l1 "$LONG_ROUNDS"
run_cell long 96 t0192-long-l2 l2 "$LONG_ROUNDS"
run_cell long 96 t0192-long-l3 l3 "$LONG_ROUNDS"

printf 'DONE at %s\n' "$(date -u +%FT%TZ)" >> "$OUT/progress.txt"
printf 'finished_at=%s\n' "$(date -u +%FT%TZ)" >> "$OUT/driver.txt"
rm -rf "$RUNS/cells/c8-c40-t0192-c8x40-l3/l3-extent" \
       "$RUNS/cells/long-c96-t0192-long-l3/l3-extent" 2>/dev/null || true
exit 0
