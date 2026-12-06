# Frontier

## sglang-1.0-gemma4-12b-l1-migration
- T001 Gemma4 12B L1 migration — ACTIVE
  - frontier: Exact GGUF service and decode graph work on v1.0, but final frozen-capacity run is short by 157,963 Full tokens (988,917 vs 1,146,880; SWA=40,960). Investigate the 1.24 GB higher v1.0 post-load weight residency versus T016 before kernel/quality/performance acceptance; do not increase mem-fraction or reduce frozen resources.
  - task: control/sglang-1.0-gemma4-12b-l1-migration/tasks/T001-gemma4-12b-l1-migration.md
