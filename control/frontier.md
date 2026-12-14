# Frontier

## sglang-1.0-gemma4-12b-l3-async-prefetch-overlap
- T001 L3 asynchronous prefetch and GPU-compute overlap — ACTIVE; fixed-ID matched 4K/8K source and latency samples complete, primary overlap acceptance NOT VERIFIED (baseline `7c7f706755065262922cf0f34d2c1aec943ce03b`).
  - frontier: offline A/B stage attribution and six-pair analysis are in the review bundle; unresolved joins are A GPU compute∩B IO, RID→dependent GPU kernel completion, actual hidden wait, and trace-on/off perturbation. Do not rerun frozen M06 or include unvalidated NVTX edits. Review bundle is hash-verified; only task-owned docs status commit/push remains.
  - task: control/sglang-1.0-gemma4-12b-l3-async-prefetch-overlap/tasks/T001-l3-async-prefetch-overlap.md
  - artifacts/review: `/data/tmp/l3-async-prefetch-overlap-20261212/review-bundle-20261214/`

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
