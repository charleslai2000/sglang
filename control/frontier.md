# Frontier

## sglang-1.0-gemma4-12b-l1-migration
- T001 Gemma4 12B L1 migration — ACTIVE
  - frontier: Packed embedding fixed the earlier memory/capacity shortfall; latest run reaches Full=1,146,880, SWA=40,960 and graph capture bs1–32 but still returns `01111111`. Find the current-v1 same-engine prefill/eager/graph first divergence and actual MMVQ/MMQ/shard routes; cross-engine T021.2 traces and source comparison do not establish a root cause. Q6_K isolated-row oracle passes; op output layout contract remains undocumented. Do not claim correctness or proceed to Humming/CTA2/fused head/FA2/quality/perf acceptance until root cause and fresh correctness close.
  - task: control/sglang-1.0-gemma4-12b-l1-migration/tasks/T001-gemma4-12b-l1-migration.md
