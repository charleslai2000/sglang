# Frontier

## sglang-1.0-gemma4-12b-l1-migration
- T001 Gemma4 12B L1 migration — ACTIVE
  - frontier: Corrected T021.2 exact-history replay captures all 48 final-prefill-token v1 boundaries; IDs, positions and outputs align, while old B/C boundary comparisons show substantial early trajectory differences without identifying a defect. Historical T021.2 independent analysis demonstrates no reproducible compute fault and explicitly rejects blind layer-11/13 oracle. Prior frozen-config service still emits `01111111`; correctness remains FAIL. Next: establish a causal same-engine prefill/eager/graph discrepancy and capture an actual internal operator input/output before any oracle or production change. Q6_K isolated-row oracle passes; CUDA dequant output layout contract remains undocumented. Keep Humming/CTA2/fused head/FA2/quality/performance acceptance gated.
  - task: control/sglang-1.0-gemma4-12b-l1-migration/tasks/T001-gemma4-12b-l1-migration.md
