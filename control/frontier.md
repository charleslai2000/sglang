# Frontier

## sglang-1.0-gemma4-12b-l1-cache-migration
- T001 L2 Host Cache migration — ACTIVE; valid ratio 0.5 pressure run had no Host hit; target may have been evicted from both tiers because total working set exceeded Host capacity.
  - frontier: `runs/l2-valid-host-ratio-20261210T090000Z/assessment.md`: Full Host=32,769, SWA Host=20,481; pressure total 75,842. Restore request host=0/device=1, which is a cache miss rather than restore evidence. Verify target Host residency/eviction ordering and design L1-only pressure with target retained on Host. Ratio 2 exceeded host RAM; keep L3/performance gated.
  - task: control/sglang-1.0-gemma4-12b-l1-cache-migration/tasks/T001-l2-host-cache-migration.md
