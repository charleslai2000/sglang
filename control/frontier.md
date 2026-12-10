# Frontier

## sglang-1.0-gemma4-12b-l1-cache-migration
- T001 L2 Host Cache migration — ACTIVE; prior restore attempts were invalid because Host capacity was misconfigured as 2 bytes; rerun with corrected ratio and establish actual Host-tier hit before correctness diagnosis.
  - frontier: `runs/l2-boundary-bisect-20261210T070000Z/assessment.md`: `--hicache-size 2` created tiny Full/SWA host pools, not 2 GiB. First post-pressure target hit was only 1 token; score mismatch is not H→D evidence. Runner now uses `--hicache-ratio 2` and collects tier attribution. Correctly demonstrate Host demotion and restore before investigating/migrating cache behavior. Preserve UnifiedRadixCache/TreeCore/controller; L3 and performance cells remain gated.
  - task: control/sglang-1.0-gemma4-12b-l1-cache-migration/tasks/T001-l2-host-cache-migration.md
