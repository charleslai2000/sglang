# Frontier

## sglang-1.0-gemma4-12b-l1-migration
- T001 Gemma4 12B migration — ACTIVE; restore official Q4_0 GGUF production path on v1.0.
  - frontier: Three frozen prompts pass exact same-checkpoint llama.cpp token parity; Q6_K M=1 native MMVQ and M=16/32 fused TileLang run with sampled numerical checks (report `runs/gguf-standard-20261209T071500Z/q6k-dispatch-check.md`). Production FP8 E5M2 startup passed at Full=1,123,829 and SWA=40,960; decode graphs 1..32 captured and smoke passed; no capacity gap investigation per user. Protocol-correct frozen T021.2 first-32 GGUF/Humming BF16-eager score 31/32 (one reached 1,024-token cap), versus historical W4A16 BF16 30/32 and FP8 29/32; targeted quality only (`runs/gguf-quality-20261209T085000Z/assessment.md`). Still open: graph replay/concurrency, Radix hits on production route, native attention vs accepted BF16 FA2, matched T020 performance. CTA2 guarded behavior has 3 CPU tests; production route/performance effect not isolated. Commits through `d8cb7f6bc3` pushed; see migration goal/plan/task.
  - task: control/sglang-1.0-gemma4-12b-l1-migration/tasks/T001-gemma4-12b-l1-migration.md
