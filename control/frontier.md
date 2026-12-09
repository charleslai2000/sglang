# Frontier

## sglang-1.0-gemma4-12b-l1-migration
- T001 Gemma4 12B migration — ACTIVE; restore official Q4_0 GGUF production path on v1.0.
  - frontier: Humming uint4 contract is proven and real-weight block matches exactly; the model loads and runs a single-token probe. Corrected standard prompt comparison is pending (use the three frozen prompt_ids, llama.cpp same-checkpoint, eager BF16 Full=65,536, Humming on, no diagnostic dumps). Integrate legacy Q6_K fused head while preserving native small batches/fallback and verify M=1/16/32 actual dispatch. Then FP8 E5M2 + SWA=40,960, Full 1,146,880 with up to 2% reduction accepted (record capacity only; no 180 MiB investigation), CTA2, FA2, Graph, Radix, targeted quality and matched T020. Commits `118332dbfa`, `aa4d494874`, `2c4598c142` pushed; `47f3ea721d` and `57ab45e9a2` pending push. Work only in sglang-1.0; protect old worktree and unrelated artifacts; do not require native MMQ full correctness first. See migration goal/plan/task.
  - task: control/sglang-1.0-gemma4-12b-l1-migration/tasks/T001-gemma4-12b-l1-migration.md
