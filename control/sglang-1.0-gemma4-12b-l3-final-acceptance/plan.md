# M06 Plan — three-tier final acceptance

Status: COMPLETE (2026-12-12)

## Result

- Six clean cells completed at 100% with zero failures; actual device and matching L2/L3 Host capacities are recorded in the final report.
- Deterministic full prompt-hash sequences match tier-to-tier within both workloads. Request-path metrics and stable drain windows are separate; all services/processes, port 31690, GPU, and exclusive lock were released.
- C-8 L3 throughput was 52.21 tok/s (+14.0% vs L1), with 10,187 storage-source accepted tokens. Long L3 was 22.66 tok/s (-32.2% vs L1), with zero accepted storage-source tokens and 663.41 GB Extent writes / 629.71 GB recycled. This is a valid workload-specific acceptance baseline, not a universal performance win.
- Both final Extent states were independently validated: published manifest and active WAL decode/replay; Long's active WAL contains 14,942 complete CRC32C-valid frames, no torn tail, and one leftover zero-byte temp manifest is disclosed. See `runs/m06-acceptance-20261212T024900Z/extent-replay-audit.jsonl`.
- Final report: `runs/M06-REPORT-20261212.md`; full metrics: `runs/m06-acceptance-20261212T024900Z/matrix-report.md` / `matrix-summary.json`. A six-hour background task cap interrupted only the first Long L2 post-benchmark drain; that attempt was preserved and the cell cleanly rerun with Long L3 in a new bounded task.

## Closed frontier

No M06 acceptance work remains. Do not change frozen Host/SWA capacity, scheduler, reclaim, or Extent policy under this Goal. If Long-context performance is a target, the measured SWA/page churn and absence of accepted L3 reuse justify a separately authorized matched investigation.

## Non-goals retained

- No new optimization algorithm, scheduler/capacity change, or Extent format change was made.
- No per-request flush and no small-scale substitute for the six cells.
- No unverified historical source reconstruction.
