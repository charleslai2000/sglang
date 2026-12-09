# Frontier

## sglang-1.0-gemma4-12b-l1-migration
- T001 Gemma4 12B migration — ACTIVE; restore official Q4_0 GGUF production path on v1.0.
  - frontier: Frozen 3-prompt same-checkpoint token parity and Q6_K dispatch/sample oracle pass; FP8 E5M2 capacity Full=1,123,829/SWA=40,960 (no gap investigation per user); frozen 32-case GGUF/Humming BF16-eager task score 31/32 with one length-capped case. Production FP8 decode Graph capture plus actual 1,024-token replay verified; output equivalence untested across FP8 vs eager BF16. Separate production serving run confirms device Radix hits (27 cached prompt tokens) and 8-way concurrency, all HTTP 200/equal short output. Reports under `runs/graph-replay-20261209T103000Z/`, `runs/serving-features-20261209T090000Z/`, and `runs/gguf-quality-20261209T085000Z/`. Still open: native v1.0 attention vs FA2, matched T020 performance, graph/eager same-dtype comparison. Latest pushed branch includes `707f6139a0`; preserve uncommitted work.
  - task: control/sglang-1.0-gemma4-12b-l1-migration/tasks/T001-gemma4-12b-l1-migration.md
