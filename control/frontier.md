# Frontier

## sglang-1.0-gemma4-12b-l1-cache-migration
- T001 L2 Host Cache migration — ACTIVE; native L2/no-L3 recovery baseline exposed a cache correctness mismatch; diagnose and fix before wider validation.
  - frontier: `runs/baseline-assessment-20261210.md`: backend=None verified, Full=65,536/SWA=40,960, forced device pressure returned cached_tokens=10,306, but restored continuation differs at 63/64 logprob positions (max 3.4926 nats), top-5 and greedy. Immediate repeat reproduces. Performance/capacity/operator/model-quality retests are gated/not authorized. Audit also found historical r61 write_through duplicate reclaim, 64-pass demand walk, floor-aware write_back shortfall/ACK redrain and async anchor pins absent from HEAD; investigate current restore boundary first, preserve UnifiedRadixCache/TreeCore/controller, then migrate only verified defects. L3 out of scope.
  - task: control/sglang-1.0-gemma4-12b-l1-cache-migration/tasks/T001-l2-host-cache-migration.md
