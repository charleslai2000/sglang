# Frontier

## sglang-1.0-gemma4-12b-t007-e-swa-window-reclamation
- T007-E SWA effective-window retention and reclaimable capacity — COMPLETE WITH EVIDENCE LIMITS (2026-12-16): send41 SWA-LRU internal tombstones erase unlocked c02 endpoint windows; send42 retains Full but joint hit is zero. Serial CPU E/F and interval=128 sensitivity replays agree; concurrent Scheduler attribution remains outside evidence.
  - task: `control/sglang-1.0-gemma4-12b-t007-e-swa-window-reclamation/tasks/T001-swa-retention-mechanism.md`
  - evidence: `/data/tmp/T007/T007-E-20261216/`; review files `/cache/tmp/sglang-1.0/`.

## sglang-1.0-gemma4-12b-t007-b-r1-admission-lock
- T007-B-R1 production admission lock and capacity revalidation — ACTIVE: WIP `0da5a3c963` pushed; lock/oracle targeted check passed and full tests passed 3/3. The revised four-cell CPU matrix is running; first-SWA-reclaim shortfall and retained-branch Inspector accounting remain to be verified.
  - task: `control/sglang-1.0-gemma4-12b-t007-b-r1-admission-lock/tasks/T007-B-R1-lock-capacity.md`
  - run: `/data/tmp/T007/T007-B-R1-20261216T0604Z/`

## sglang-1.0-gemma4-12b-l1-l2-full-capacity-baseline
- T001 Full-capacity L1+L2 C-8 baseline — BLOCKED (2026-12-15): one fixed 40×20 run completed 800/800, zero failures, but L2 covered only 72.1% of Full-prefix trie and 65.0% of one active SWA window; repeated KV retractions and mlock failures make it non-qualifying partial-coverage evidence. Reopen only with a revised host/memlock capacity plan and explicit authorization for further serving runs; no L3 follow-on.
  - task: `control/sglang-1.0-gemma4-12b-l1-l2-full-capacity-baseline/tasks/T001-full-capacity-c8.md`
  - evidence: `control/sglang-1.0-gemma4-12b-l1-l2-full-capacity-baseline/runs/T001-L1-L2-C8-20261215.md`; raw `/data/tmp/l3-async-prefetch-overlap-20261212/t003-c8-concurrency-20261214T224700Z/l1-l2-full-capacity-c8-20261215/`

## sglang-1.0-gemma4-12b-l3-async-prefetch-overlap
- T001 L3 asynchronous prefetch and GPU-compute overlap — COMPLETE WITH LIMITATIONS (2026-12-14; baseline `7c7f706755065262922cf0f34d2c1aec943ce03b`).
  - result: the six fixed-ID pairs remain descriptive source/latency evidence; one bounded trace shows Runtime-correlation-linked GPU activity during the software-observed L3 read. Hidden wait/dependent-kernel critical path, causal benefit and trace perturbation remain NOT VERIFIED; incomplete graph-node mapping and unmatched Runtime launches are documented. No physical-media inference.
  - report/code identities: `control/sglang-1.0-gemma4-12b-l3-async-prefetch-overlap/runs/T001-CLOSEOUT-20261214.md`; `/data/tmp/l3-async-prefetch-overlap-20261212/runs/targeted-4k-8k-20261214/attribution-20261214/FINAL-VERIFICATION.md` and analyzer.
  - artifacts/review: `/data/tmp/l3-async-prefetch-overlap-20261212/review-bundle-20261214/`; RC1/RC2 immutable.
- T002 Extent L3 SWA direct-read optimization — DONE (2026-12-14); evidence supports default-on recommendation for compatible Gemma4 Extent SWA Host Pools, committed default stays off. Final code `846e29d2c6` (pushed; plus `2f2f3b2a83`, `4157ca7c59`); 151 passed/1 skipped. Production pointer audit and 2,046/2,046 exact page-hash recovery verified. Six fixed-fixture pairs: 4K TTFT −1.1403 s SD 0.0260 (−65.9%), 8K −1.2088 s SD 0.0347 (−62.7%), TPOT unchanged; B direct dispatch true all cells; attribution removes 2,937.18 ms staging after read, Full reads unchanged, index-lock wait negligible.
  - review diff: `control/sglang-1.0-gemma4-12b-l3-async-prefetch-overlap/runs/T002-SWA-DIRECT-READ.diff` (SHA-256 `4b6a5bcc372034bb82aa42124b22ed22ffbbf3d78982af7975e35c958f96781d`)
  - report: `control/sglang-1.0-gemma4-12b-l3-async-prefetch-overlap/runs/T002-FINAL-EVIDENCE-20261214.md`; raw `/data/tmp/l3-async-prefetch-overlap-20261212/t002-serving-ab-20261214T200000Z/`
  - task: `control/sglang-1.0-gemma4-12b-l3-async-prefetch-overlap/tasks/T002-extent-swa-direct-read.md`
- T003 C-8 concurrency A/B for Extent SWA direct-read — DONE (2026-12-15), descriptive traced single pair; no C-8 improvement demonstrated. Matched ordered request hashes and 800/800 success in both arms. Direct-on vs off throughput 0.1963 vs 0.2140 req/s (−8.28%), average latency 198.68 vs 183.54 s, average TTFT 114.09 vs 77.46 s; TPOT was lower (0.3317 vs 0.4160 s). Cache-hit rates differed (0.1582 vs 0.2361); `SGLANG_HICACHE_EXTENT_IO_TRACE=1` was active in both, and event counts do not prove optimized dispatch (NOT VERIFIED). One pair and tracing/source differences prevent causal conclusions; no physical-media inference.
  - task/results: `control/sglang-1.0-gemma4-12b-l3-async-prefetch-overlap/tasks/T003-c8-direct-swa-concurrency.md`; raw artifacts `/data/tmp/l3-async-prefetch-overlap-20261212/t003-c8-concurrency-20261214T224700Z/`; services and GPU resources cleaned up.

## sglang-1.0-gemma4-12b-l3-recovery-reliability
- T001 Recovery reliability and wait_complete stall — COMPLETE (2026-12-11); M02/M03/M04 frozen.
  - result: wait_complete now tracks joint acknowledged progress, votes after the ACK drain, retires a no-progress operation with `prefetch_stalled` only after `io_finished`, and releases a late/duplicate ACK's untransferred tail once. All-or-nothing Full/SWA and native retry/capacity/cancel paths preserved.
  - evidence: 28 lifecycle tests (8 M05), 7 sidecar, 6 sidecar-restore, 8 request-id, 10 grouped-backup, 7 backup-settlement, 139 Extent; 7-round c32 with 5% backend failures and delays returned to full 16,352-token hit/prefetch with no errors or hangs; matched c1 outputs stable.
  - report: control/sglang-1.0-gemma4-12b-l3-recovery-reliability/runs/M05-REPORT-20261211.md
  - task: control/sglang-1.0-gemma4-12b-l3-recovery-reliability/tasks/T001-recovery-reliability.md

## sglang-1.0-gemma4-12b-l3-final-acceptance
- T001 Final three-tier HiCache acceptance — COMPLETE (2026-12-12); M02–M05 frozen.
  - result: six clean C-8/Long L1/L2/Extent cells, all requests pass, matched host capacity and stable drain; C-8 L3 +14% vs L1, Long L3 -32% with no accepted storage-source hits and 19.31 Extent turnovers. Workload-specific acceptance only.
  - report: control/sglang-1.0-gemma4-12b-l3-final-acceptance/runs/M06-REPORT-20261212.md
  - task: control/sglang-1.0-gemma4-12b-l3-final-acceptance/tasks/T001-final-three-tier-acceptance.md

## sglang-1.0-gemma4-12b-l3-extent-migration
- T001 M04 Extent migration/recovery — COMPLETE WITH LIMITATIONS (2026-12-12); RC2 adds replay-order and WAL rollback fixes without changing RC1/M06.
  - result: 142 passed, 1 skipped; real cold-process Full/SWA L3 restart restored 4K/8K prefixes and matching greedy output; kernel build/startup recipe versioned.
  - evidence: control/sglang-1.0-gemma4-12b-l3-extent-migration/runs/RC2-CLOSEOUT-20261212.md; run artifacts in `/data/sglang-hicache/gemma4-12b/runs/rc2-extent-recovery-20261212T173000Z/`.
  - remaining: no per-page checksum; physical-media cold IO/fresh-prime matched pair remain unmeasured; E052 refs unresolved.
  - task: control/sglang-1.0-gemma4-12b-l3-extent-migration/tasks/T001-l3-extent-migration.md

## sglang-1.0-gemma4-12b-t007-m-gpu-endpoint-protection
- T007-M real GPU endpoint protection integration — ACTIVE: cache-hit output divergence was isolated to Prefill shape by a 1,023+1 cold control; real E/F three-round endpoint chains pass path association. Two-client overlap and an E/F concurrent 800-request GPU replay are running under the original byte budget; capture capacity/reclaim, correctness, and lifecycle evidence before freezing.
  - task: `control/sglang-1.0-gemma4-12b-t007-m-gpu-endpoint-protection/tasks/T001-gpu-endpoint-lifecycle.md`
  - evidence: `control/sglang-1.0-gemma4-12b-t007-m-gpu-endpoint-protection/runs/`; review files `/cache/tmp/sglang-1.0/`.
