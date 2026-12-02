# T021 — model quality qualification

Status: ACTIVE · Frozen tree `9cc7b886cb` (tag `gemma4-12b-3090-l1-v1.0`)

## Requirements

1. Same official QAT Q4_0 checkpoint in all arms.
2. A: llama.cpp + FP16 KV (independent reference). B: stock GGUF SGLang + FP8 KV.
   C: frozen optimized SGLang + FP8 KV.
3. Reuse LM Evaluation Harness and RULER: MMLU-Pro, GPQA Diamond, TruthfulQA MC2,
   IFEval, RULER 8K/16K/30K.
4. Identical item sets, prompts, no-thinking mode and decoding parameters.
5. Prove the optimizations are actually active (Humming, FA2, fused Q6_K, graphs).
6. Add a representative c32 correctness regression.
7. Per-dataset scores, paired differences, confidence intervals.
8. Locate the cause of any stable regression; never relax the correctness standard.
9. No equivalence claim without sufficient evidence.
10. One Markdown report, committed and pushed.

## Work area

`control/gemma4-12b-quality-qualification/` (durable report, scripts, and status); raw benchmark evidence under `/data/sglang-hicache/gemma4-12b/runs/t021/`.

## Objective

Qualify frozen optimized SGLang arm C against stock arm B and independent llama.cpp arm A on the same official checkpoint, prompts, decoding and shared items; document material unresolved gaps without claiming equivalence prematurely.

## Inputs

Frozen tag `gemma4-12b-3090-l1-v1.0` at `9cc7b886cb`; official QAT Q4_0 GGUF SHA256 `93567e57a8fe10b23569b9d9ec38cd005deedf71e29477c421a4b83f418a538b`; LM Evaluation Harness 0.4.13; RULER fixture; raw runs under `/data/sglang-hicache/gemma4-12b/runs/t021/`.

## Completion

Validated three-arm scores and paired uncertainty, trigger evidence for Humming/FA2/fused-head/graphs, c32 regression, caveats and unresolved causes; report committed and pushed with scripts, task, plan, and frontier updated.

## Result

Final evidence and report are assembled. The report finds no blanket equivalence; C's optimized kernels are positively captured, valid MC2 uses native continuation logprobs, and the A-vs-SGLang MMLU-Pro gap remains unresolved after the BF16 diagnostic.

## Remaining

Finalize documentation audit, test the changed analysis and probe scripts, then commit and push the report plus reproducible qualification harness. Verify remote push and update status to DONE.
