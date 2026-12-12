# M04 Plan — L3 Extent Storage migration (closeout)

## RC2 addendum (2026-12-12)
- Closed replay resurrection and WAL commit rollback hazards; event-ordered replay handles commit/drop/clear chronology, and uncertain rollback faults the namespace closed.
- Final Extent suite: 142 passed, 1 skipped. Real Full/SWA separate-process Extent restart restored fixed 4K/8K prefixes, 4,095/8,191 tokens, and greedy `[236771]`; wrapper DONE and cleanup verified.
- Versioned the supplemental SM86 GGUF build recipe and CMake install/output location. common_ops SHA256 `c73a394be665bbf5ab22f3ed49bf201d5d4509259976d995a85022fc95016842`; auxiliary KV-transfer registration library `fe6c5b4238a4228b45d54f36bb5d772d95c0422ea83071050f85f728b66f4e16`.
- RC1 and its target are unchanged; no M06 matrix rerun. Full RC2 diff, evidence paths/hashes, and residual caveats: `runs/RC2-CLOSEOUT-20261212.md`.
- Still unmeasured: physical-media cold I/O/fresh-prime matched pair. No page checksum. Native-write fast path refused until rollback-safe.

## Outcome
M04 is complete with limitations. Extent is registered as a native L3 backend, Full+SWA backup is one fail-closed group transaction, normal restart and real process-crash recovery pass, reclaim preserves surviving group members, and the warm-cache paired restore was measured for both FastFile and Extent. Physical-media cold I/O was not measured.

Task-owned commits, all pushed to `origin/v1.0-3090-gemma4`:

- `b91f84791e` — optional storage group API + failure-injector forwarding.
- `cc8ccd9a08` — Extent migration/registration, WAL/manifest/checkpoint/reclaim, native aggregated I/O, controller Full+SWA group transaction.
- `832a2d3773` — replay fix: preserve surviving committed-group members across `DROP_SLOT`; install grouped/ungrouped entries in WAL commit order; five regressions.
- `b467a9484b` — closeout reports, RCA, matched restore measurement, fixture runners, tracer/probe.
- `48d1fc57b5` — read-amplification attribution correction and checksum caveat.

Remote branch contains task commits through `c8ef9fc515`; this documentation commit is later.

## Accepted evidence
- Native FastFile L3→Host→Device baseline: `runs/native-baseline-20261210T213000Z/output/restore-verdict.json` (`pass: true`; 4K/8K cold-process restore, output `[236771]`; prime shutdown was not fully orderly but was reaped).
- Extent restart recovery: `runs/extent-recovery-20261211T071000Z/restore/probe.json` (4,095/8,191 cached tokens, matching output).
- Replay RCA and correction: `runs/paired-performance-20261211T073000Z/warm-restore-rca.md` and the dated postscript in `assessment.md`. Old replay invalidated group 4 when slot 1 was reclaimed; fixed replay returns 4K 4,096/4,096, 8K 8,192/8,192 at seq 405.
- Corrective fresh-service replay on a sparse copy: `runs/extent-warm-replay-20261211T100800Z/replay-verdict.json` (functional pass; 3,434 preadv / 499,441,664 B; source hashes unchanged; clean stop).
- Matched FastFile restore on a sparse copy: `runs/fast-file-warm-replay-20261211T102000Z/replay-verdict.json` (functional pass; 14,332 readv / 435,863,552 B; clean stop).
- Paired comparison: `runs/matched-restore-io.md`. Warm-cache trigger TTFT Extent 1.602/2.889 s vs FastFile 18.923/29.670 s; replay TTFT 0.130/0.130 vs 0.128/0.136 s; restore volume identical (4,095/8,191; load-back 5,118/9,213).
- Tests: Extent suite **139 passed, 1 skipped**; grouped-backup controller 9, backup settlement 7, write-back ordering 2, unified HiCache regressions 8, storage format tag 6. Regressions include partial group reclaim, later ungrouped rewrite, real `os._exit` crash with committed/uncommitted groups, and short aggregate/vectored reads as misses.

## Constraints preserved
- M02 compute/capacity/quality settings unchanged: `max_total_tokens=1146880`, Full capacity 1,123,829, SWA 40,960, `max_running_requests=32`, `swa_full_tokens_ratio=0.8`.
- M03 Rust TreeCore and `SGLANG_HICACHE_SKIP_HOST_DUPLICATE_RECLAIM=True` unchanged; M03 not rerun.
- No official backend modified to force compatibility; FastFile baseline uses rank-suffix keys.
- Native writes remain default-off (the `l3wal` crate is unavailable).
- Scheduler/SWA staging read amplification was observed but not changed; it is M02-frozen.

## Legacy source provenance
- Extent backend/allocator: `e281df36359904a05980275613f38954e1b9c349`.
- Checkpoint/close fix: `fe04ad4d88f1fefe7f707aa78e72bc6fd6f1d7c8`.
- Group transaction: `e2f272f193ec90ccf2657de1616b86fb73459b9d`.
- Checkpoint signal change: `1ab91c507dc5a8cf41f23dfb1e8968f858ffd42c`.
- E052 refs `fe82c69d99` and `a1f4f7c913` remain unresolved and were not used.

## Residual limits
- No per-page checksum; arbitrary corruption is undetectable, short/missing reads become misses.
- Warm fixtures are copies of a mutated namespace, not fresh primes; no physical-media cold I/O or drop-caches.
- FastFile used one read worker; Extent uses buffered aggregated I/O. One pair per size, not a throughput benchmark.
- `recency_order` checkpoint indexes apply to the post-replay entry list; LRU order after replay may differ (eviction only).
- Optional follow-up: reduce the 4K restore over-read (excess equals the 389 relocated refs, suggesting a double read) without touching frozen scheduler policy.

## Artifacts / workspace
All evidence is under `control/sglang-1.0-gemma4-12b-l3-extent-migration/`. Fixture services are stopped and reaped; ports 31678/31679 free; GPU 1 MiB/0%; designated lock free; 6.2 GiB free at closeout. Unrelated M02/control worktree changes remain unstaged; do not rewrite them.
