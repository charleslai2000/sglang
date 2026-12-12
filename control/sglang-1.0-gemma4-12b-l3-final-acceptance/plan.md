# M06 Plan — three-tier final acceptance

Status: ACTIVE (2026-12-12)

## State

- Baseline: M04/M05 closeout `55ec8e7064`; branch `v1.0-3090-gemma4`.
- Frozen compute/capacity: M02 Q4_0 GGUF + Humming, FP8 E5M2, Full 1,123,829,
  SWA 40,960, chunked prefill 2,048, full decode graph, Rust TreeCore.
- L3 path: M04 Extent buffered IO + M05 recovery fixes; duplicate reclaim off.
- Disk after owner-authorized cleanup: ~264 GiB free. M06 raw L3 namespaces
  will use `/data/sglang-hicache/gemma4-12b/m06-runs/` with 32 GiB logical
  capacity per L3 cell and an 8 GiB `min_free_space` guard.

## Frontier

1. Port the deterministic T019.2 fixture flags to the current benchmark
   (`--fixed-history-tokens`, request hash log, deterministic sub-question
   ownership) and add p50/p95 TTFT/TPOT + failure counts to the summary.
2. Build the six-cell driver and analyzer; run the C-8 L1/L2/L3 cells first,
   verify host Full/SWA token counts and Extent capacity from logs.
3. Run the long-context L1/L2/L3 cells.
4. Analyze per-cell native metrics, Full/SWA D2H/H2D, Extent writes/recycles,
   coverage and amplification, and normal-vs-drain timing.
5. Write the final report, update Task/frontier, commit/push task-owned changes.

## Non-goals

- No new optimization algorithm, scheduler/capacity change, or Extent format
  change.
- No per-request flush and no small-scale substitute for the six cells.
- No rewrite/reconstruction of unverified historical source.
