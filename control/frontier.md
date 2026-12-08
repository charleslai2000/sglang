# Frontier

## sglang-1.0-gemma4-12b-l1-migration
- T001 Gemma4 12B migration — ACTIVE; 2026-12-08 official W4A16 baseline-first.
  - frontier: preserve and pause GGUF operator diagnosis. Native W4A16 eager BF16 baseline completed; correctness remains unresolved. HF oracle is closed. vLLM reproduced the three original saved prompt continuations through the same caps and captured its per-token logprobs; no aligned SGLang probability comparison. Fixed T021.2 eager W4A16 replay returned three one-token outputs. FP8 KV differed on two outputs. Radix reproduced BF16 outputs and reported 4 cached tokens on repeated requests. CUDA-graph-eligible run reproduced outputs but did not evidence capture/replay. No valid throughput benchmark or capacity stress; full acceptance NOT PASSED. Next capture graph state/capture logs, then run bounded comparable throughput/capacity experiments; see `runs/w4a16-20261208/closeout-20261208.md`.
  - task: control/sglang-1.0-gemma4-12b-l1-migration/tasks/T001-gemma4-12b-l1-migration.md
