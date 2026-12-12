# M06 T001 — Final three-tier HiCache acceptance

Status: DONE (2026-12-12)

## Work area

`/home/ubuntu/workspaces/3rdparty/sglang-1.0`, branch `v1.0-3090-gemma4`;
GPU lock `/tmp/f1-r16b-gpu-exclusive.lock`.

## Objective

Run and report the six-cell L1 / L1+L2 / L1+L2+Extent matrix on the frozen
Gemma4 12B Q4_0 production path, using the T019.2 workload fixture and v1.0
native metrics, without changing frozen compute/capacity/reclaim policy.

## Inputs

- M04/M05 closeout `55ec8e7064`.
- T019.2 fixture: C-8 40x20 1,024/256; long 96x5 5,000/256; seed 42, Poisson 8,
  max parallel 64, ShareGPT.
- Extent backend with `max_size`, `min_free_space`, `file_size`; 32 GiB logical,
  8 GiB host budget, `write_back`, `wait_complete`.
- Native metrics: `cached_tokens_total`, `prefetched_tokens_total`,
  `load_back_tokens_total`, `hicache_backup_tokens_total`,
  `hicache_backup_bytes_total`, `storage_prefetch_*`, `forward_execution_seconds_total`.
- Extent `[P3] evt=extent_write/extent_recycle` logs and manifest.

## Completion

See `../goal.md` completion 1–6. A cell is not accepted if any request fails,
the service OOMs/hangs, the measured host capacity differs between L2 and L3,
or the background drain is cut short by teardown.

## Result

- All six clean acceptance cells passed request completion: C-8 800/800 each; Long 480/480 each; zero failed requests. Full device pools were 1,123,829 Full / 40,960 SWA. L2 and L3 Host allocations matched exactly at 564,829 Full / 20,587 SWA tokens (4.63 / 3.37 GB).
- Complete ordered fixed-history prompt hash sequences matched for all tiers (800 C-8 records and 480 Long records). Each hierarchical cell reached stable post-benchmark drain in 36 s, then service teardown reaped the process group. GPU returned to 1 MiB / 0%, port 31690 and exclusive lock free.
- C-8 throughput: L1 45.80, L2 49.61, L3 52.21 tok/s; L3 improves 14.0% vs L1. Long: L1 33.42, L2 33.17, L3 22.66 tok/s; L3 regresses 32.2% vs L1. L3 query / prefetched / accepted storage-source tokens are distinct: C-8 163,355 / 96,224 / 10,187; Long 19,694 / 14,232 / 0. No `prefetch_stalled` in either L3 cell.
- Extent trace and final manifest/WAL evidence show C-8 L3 159.04 GB writes, 11.85 GB reads, 106.91 GB recycled, 30.91 GB replayed live; Long L3 663.41 GB writes, 2.35 GB reads, 629.71 GB recycled, 31.09 GB replayed live. Long reached 19.31 store turnovers without accepted storage-source reuse. The Long manifest checkpoint is older than its active WAL; a read-only CRC32C/sequence-validated WAL replay is recorded in `runs/m06-acceptance-20261212T024900Z/extent-replay-audit.jsonl`. A zero-byte temporary manifest file remains and is reported; published manifest plus active WAL replay consistently.
- Verdict: the accepted Extent path participates and helps this C-8 fixture, but this configuration is not a general long-context performance win. The extreme Long write/recycle amplification and zero accepted L3 reuse are next-stage evidence; any Host/SWA capacity or policy change requires separate authorization and matched testing.
- Report: `runs/M06-REPORT-20261212.md`; detailed generated tables: `runs/m06-acceptance-20261212T024900Z/matrix-report.md` and `matrix-summary.json`. M02 quality/equivalence caveat and M03 978/0/1 result are carried forward, not rerun.
- Historical comparison caveat: M06 uses deterministic FIFO ready ordering; T019.2 used random-ready ordering, so historical throughput/reuse deltas are directional, not a strict scheduling-matched A/B.

## Remaining

- No acceptance work remains. Preserve raw M06 extent data and audit artifacts; no cleanup was needed. Final M06 report/control updates are pending task-only commit/push; unrelated worktree changes remain unstaged.
