# Plan — T021.1 numerical discrepancy diagnosis

## Current state

COMPLETE; diagnostics complete, no production defect isolated. T021 quality qualification is complete; this follow-on targets its unresolved A-vs-SGLang MMLU-Pro gap and c32 exact-output instability without reopening or changing T021.

## Established evidence

- Frozen optimization source: tag `gemma4-12b-3090-l1-v1.0` at `9cc7b886cb`; current report/control HEAD is `8c9b451edb`.
- A/B have 250 of the common 840 items where A strict extraction is correct and stock B wrong. All 250 are in C; C scores 78/250 on that subset. Use a 16-item stratified subset, preserving all subject coverage as feasible and favoring shared A-correct/B-wrong/C outcomes.
- T021 scoring prompts are not directly token-identical at the harness-input layer: A's `arg_0` is serialized messages while B/C use a rendered string; prior prompt parity validated a single 1,459-token MMLU-Pro prompt, not these 16. Reconstruct official final prompts, then explicitly tokenize identically for both implementations.
- The T018 reference forward driver / FP32 dequantized linear oracle are available under `control/gemma4-12b-qat-gguf-compact/runs/`.
- GPU was idle at initial inspection; project exclusive lock path is `/tmp/f1-r16b-gpu-exclusive.lock`. Every GPU workload must record an intent and use a bounded durable run directory under `/data/sglang-hicache/gemma4-12b/runs/t0211/`.

## Completed matched-input diagnostics

- Frozen selected-16 and exact official prompt IDs; llama.cpp, stock SGLang, T018 FP32 Linear Oracle and oracle greedy continuations captured with BF16 KV/no Radix and zero cache. `compare_first_step.py`, `compare_trajectories.py`, `compare_oracle.py`, `compare_exact_trajectories.py` preserve numerical summaries. The oracle improves llama.cpp top20 overlap and exact trajectory count (14/16 vs stock 12/16) but does not isolate a faulty operator; full vocabulary logits were not captured.
- Corrected optimized-C matrix now submits only the common official prompt IDs (prior c1 attempt inadvertently included 4 reference suffix IDs and is superseded). All four prompt-only cells c1/c32 eager/decode graph have 16/16 items, 0 cached tokens, identical prompt lengths. c32 diagnostic config uses `chunked_prefill_size=0` because standard 8192 chunk with 32 max-running requests yields 49,217-token SWA cap >14.8-GiB KV budget; c32 Full/SWA pool was 313,574/32,833 BF16 tokens. Prefill CUDA Graph stayed disabled; full decode Graph captured successfully at c1 and c32.
- Pairwise optimized-C top-1 matched 16/16 in every comparison. Mean top20 overlap / mean common-token |logprob delta|: c1 eager vs c32 eager 19.625/20 and 0.05549; c1 eager vs c1 graph 19.6875/20 and 0.05389; c1 eager vs c32 graph 19.5625/20 and 0.06332. Against stock BF16 c1/c32 eager/c1 graph/c32 graph top1 also matched 16/16; overlap 18.875/18.8125/18.8125/18.75 and mean common-token |Δ| 0.22241/0.21199/0.21412/0.21406. This 16-prompt top20 evidence finds no c32/graph mode-specific defect; it is not full-logit equivalence or an explanation for the aggregate benchmark gap.
- Raw captures: `/data/sglang-hicache/gemma4-12b/runs/t0211/matrix/{c1-eager-promptonly,c32-eager-r3,c1-graph-promptonly,c32-graph-promptonly}/logits.json`; summary `matrix-comparison-promptonly.json`. Corrected capture harness truncates frozen 4-token suffix file at `prompt_token_count`.

## Next action

Complete report and durable task updates. No production change or shared-840 rerun is justified without a specific implicated numerical operator; retain explicit uncertainty and full-logit limitation.

## Exit

See `tasks/T0211-token-aligned-logits.md`; update this plan and `control/frontier.md` only when its evidence-backed result is complete.
