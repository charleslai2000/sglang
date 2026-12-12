# Frontier

## sglang-1.0-gemma4-12b-l3-recovery-reliability
- T001 Recovery reliability and wait_complete stall — COMPLETE (2026-12-11); M02/M03/M04 frozen.
  - result: wait_complete now tracks joint acknowledged progress, votes after the ACK drain, retires a no-progress operation with `prefetch_stalled` only after `io_finished`, and releases a late/duplicate ACK's untransferred tail once. All-or-nothing Full/SWA and native retry/capacity/cancel paths preserved.
  - evidence: 28 lifecycle tests (8 M05), 7 sidecar, 6 sidecar-restore, 8 request-id, 10 grouped-backup, 7 backup-settlement, 139 Extent; 7-round c32 with 5% backend failures and delays returned to full 16,352-token hit/prefetch with no errors or hangs; matched c1 outputs stable.
  - report: control/sglang-1.0-gemma4-12b-l3-recovery-reliability/runs/M05-REPORT-20261211.md
  - task: control/sglang-1.0-gemma4-12b-l3-recovery-reliability/tasks/T001-recovery-reliability.md

## sglang-1.0-gemma4-12b-l3-final-acceptance
- T001 Final three-tier HiCache acceptance — ACTIVE (2026-12-12); M02–M05 frozen.
  - frontier: run the T019.2 C-8 40x20 and long 96x5 fixture across L1/L2/Extent, verify actual Full/SWA host capacity and Extent capacity, then report TPS/TTFT/TPOT/duty, layer reuse and IO, persistence/coverage/write amplification, and drain time without changing frozen config.
  - task: control/sglang-1.0-gemma4-12b-l3-final-acceptance/tasks/T001-final-three-tier-acceptance.md
