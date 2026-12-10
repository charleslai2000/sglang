# Frontier

## sglang-1.0-gemma4-12b-l1-cache-migration
- T001 L2 Host Cache migration — ACTIVE; begin with native v1 L1+L2/no-L3 recovery baseline, then audit/port only proven gaps and run paired L1/L2 performance.
  - frontier: Official Full duplicate reclaim, SWA duplicate lifecycle, host allocation rollback and T019.2 patterns are present in source in part; no current v1 L2 service recovery evidence yet. First task is adapt the historical L2-only probe to frozen M02 L1 compute config, verify backend=None and actual host demote/restore under bounded device pressure; then audit Full/write_through, Full prefix chain, SWA lifecycle, write_back reservations, async cancel/ownership. No L3, no quality/capacity/operator retesting.
  - task: control/sglang-1.0-gemma4-12b-l1-cache-migration/tasks/T001-l2-host-cache-migration.md
