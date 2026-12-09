# Frontier

## sglang-1.0-gemma4-12b-l1-migration
- T001 Gemma4 12B migration — ACTIVE; restore official Q4_0 GGUF production path on v1.0.
  - frontier: Three frozen prompts pass exact same-checkpoint llama.cpp token parity; Q6_K M=1 native MMVQ and M=16/32 fused TileLang run with sampled numerical checks (report `runs/gguf-standard-20261209T071500Z/q6k-dispatch-check.md`). Production FP8 E5M2 startup passed at Full=1,123,829, SWA=40,960; Full request 1,146,880 was profiled down; record only, no user-required gap investigation/hard 98% gate. Decode CUDA Graph buckets 1..32 captured and one smoke passed, but replay equivalence/concurrency and Radix reuse/concurrency remain. CTA2 safe heuristic guard is implemented/tested (3 CPU tests); actual production speed/dispatch still unmeasured. Next: Graph replay plus concurrency/Radix paired service, then native attention FA2 comparison, frozen quality and matched T020 cells. Commits pushed through `6e350dfb1f`. See migration goal/plan/task.
  - task: control/sglang-1.0-gemma4-12b-l1-migration/tasks/T001-gemma4-12b-l1-migration.md
