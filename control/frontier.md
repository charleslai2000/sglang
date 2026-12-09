# Frontier

## sglang-1.0-gemma4-12b-l1-migration
- T001 Gemma4 12B migration — ACTIVE; restore official Q4_0 GGUF production path on v1.0.
  - frontier: Humming uint4 contract and real GGUF block match are proven. Standard eager BF16/Humming output parity now passes all three frozen prompts against same-checkpoint llama.cpp (exact generated token IDs; Full=65,536, SWA=40,960), report `runs/gguf-standard-20261209T071500Z/assessment.md`. Q6_K fused candidate is restored at the GGUF matmul seam with native small batches and chunked current-layout fallback, but M=16/32 numerical/dispatch verification is still open. Next production FP8 E5M2 capacity: Full baseline 1,146,880 with up to 2% reduction accepted (minimum 1,123,942), SWA=40,960; record actual/delta and do not investigate ~180 MiB difference. Then CTA2, FA2, Graph, Radix, targeted quality and matched T020. Commits pushed through `dfd33cb3f0`. Work only in sglang-1.0; protect old worktree and unrelated artifacts. See migration goal/plan/task.
  - task: control/sglang-1.0-gemma4-12b-l1-migration/tasks/T001-gemma4-12b-l1-migration.md
