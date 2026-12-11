# M05 Plan — L3 recovery reliability

## State
- M02/M03/M04 accepted and frozen. M05 code is committed at `6fde544834`;
  this plan and its report are later documentation commits.
- M04 closeout: `control/sglang-1.0-gemma4-12b-l3-extent-migration/runs/M04-CLOSEOUT-20261211.md`.
- V100 E051/c3212da455 is unavailable: `gpushare-v100` refuses SSH. Use only local v1.0 mechanisms and tests; do not reconstruct unverified legacy code.
- Disk 6.2 GiB free; no active GPU workload or lock holder at start.

## Frontier
COMPLETE. Evidence and residual risks are in
`runs/M05-REPORT-20261211.md`; the accepted stress run is
`runs/c32-stress-20261211T123500Z/`.

## Non-goals
- No legacy Ready Horizon/complete recovery state machine.
- No Extent backend optimisation, no new storage format, no namespace copy of the M04 paired data.
- No scheduler redesign or forced buffer release.
