# Frontier

## sglang-1.0-gemma4-12b-l1-cache-migration
- T001 L2 Host Cache migration — ACTIVE; initial Host capacity was misconfigured and corrected ratio exceeded available host RAM; size a viable ratio and prove Host-tier restore before diagnosing cache behavior.
  - frontier: `runs/l2-boundary-bisect-20261210T070000Z/assessment.md`: ratio 2 startup requested SWA Host 13.42 GB with 8.65 GB free and failed before requests. Pick a ratio fitting host RAM while retaining the 10,306-token target in Full Host; require tier attribution on the restore request. Preserve unified architecture; L3 and performance remain gated.
  - task: control/sglang-1.0-gemma4-12b-l1-cache-migration/tasks/T001-l2-host-cache-migration.md
