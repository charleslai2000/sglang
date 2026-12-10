# Frontier

## sglang-1.0-gemma4-12b-l1-cache-migration
- T001 L2 Host Cache migration — ACTIVE; implementation integrated, genuine Full/SWA Host restore and exact scored correctness established, but write-through reclaim effect under pressure is not yet demonstrated.
  - frontier: `runs/l2-reclaim-ab-20261210.md`: ON/OFF four-filler runs both hit 4,095 Host + 1 Device with exact 64-position logprob/top-5 and greedy match; D2H/H2D run-level counters identical, so no reclaim effect inferred. Passive residency endpoint unavailable. Eight fillers exceeded SWA Host=24,577 and were rejected pre-probe (workset=36,873). Native Rust test blocked by tch/PyTorch toolchain mismatch; final Python test rerun, pressure/reclaim-specific observation, write_back bounds/async lifecycle audit, and L1 vs L1+L2 performance remain.
  - task: control/sglang-1.0-gemma4-12b-l1-cache-migration/tasks/T001-l2-host-cache-migration.md
