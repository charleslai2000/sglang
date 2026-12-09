# Frontier

## sglang-1.0-gemma4-12b-l1-migration
- T001 Gemma4 12B migration — ACTIVE; production recipe frozen, targeted quality/correctness disposition remains open.
  - frontier: Final production FP8 E5M2/CTA2/Graph/Radix GGUF same-fixture T021.2 run is 29/32 vs BF16/eager 31/32 (net −2/32 on this small diagnostic set); BF16 sole failure was business:51 length cap, not psychology:48. Final FP8 failures: health:21 wrong, philosophy:24 Question: stop, chemistry:49 length cap. Full capacity 1,123,829 (~2.0% below 1,146,880) / SWA 40,960 accepted per user; do not repeat capacity, graph, operator, or serving-feature checks. Three-prompt parity, selected-row Q6_K oracle, same-dtype graph/eager replay, and Radix probes passed only within bounded scope; full GGUF equivalence unresolved. Active-v1 phase-separated performance and decision not to port old FA2 without demonstrated regression are in `control/sglang-1.0-gemma4-12b-l1-migration/runs/M02-CLOSEOUT-20261209.md`. Keep migration open; no full acceptance claim.
  - task: control/sglang-1.0-gemma4-12b-l1-migration/tasks/T001-gemma4-12b-l1-migration.md
