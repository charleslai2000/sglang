# T021.1 — token-aligned MMLU-Pro numerical diagnosis

Status: DONE — investigation closed without an isolated production defect

## Work area

`control/gemma4-12b-numerical-debug/`; raw captures under `/data/sglang-hicache/gemma4-12b/runs/t0211/`.

## Objective

Using the common official MMLU-Pro 840-item set, select 16 representative cases prioritizing A-correct/B-wrong; run matched token-ID teacher-forced logits for llama.cpp and stock SGLang at c1/eager/no-Radix/matched KV precision; compare with the T018 independent FP32 Linear Oracle; localize any material mismatch to its first layer and independently validate the implicated operator. For optimized C, compare fixed token sequences c1/c32 eager/graph to test state/slot contamination. Fix only a proven defect, then rerun paired scoring on the common 840 items under unchanged official prompts/scorer and commit/push reproducible artifacts/report/code/tests.

## Inputs

T021 report and raw data: `control/gemma4-12b-quality-qualification/runs/T021-MODEL-QUALITY.md`, `/data/sglang-hicache/gemma4-12b/runs/t021/`. Frozen source tag `gemma4-12b-3090-l1-v1.0` = `9cc7b886cb`; current HEAD `8c9b451edb`. T018 driver/oracle under `control/gemma4-12b-qat-gguf-compact/runs/`. Shared GPU lock `/tmp/f1-r16b-gpu-exclusive.lock`.

## Completion

1. Persist exact 16 item identities, original A/B/C outcomes, official prompt bytes/token IDs, engine/build identity, KV and execution-mode parity.
2. Complete same-token teacher-forced comparisons and independent oracle checks; report numeric metrics and thresholds before interpreting.
3. If a discrepancy is material, find the first layer/operator responsible and prove it with an independent oracle; otherwise document the supported boundary.
4. Complete C's fixed-sequence c1/c32 eager/graph comparisons with clean slot/cache state and establish whether any observed difference implicates state reuse.
5. If and only if a concrete defect is isolated, fix it without changing precision/acceptance criteria; run relevant tests and the shared 840-item paired rerun. If no defect is isolated, report unresolved causes explicitly, not as equivalence.
6. Commit and push final report, harness and justified changes; update this Task, plan, and frontier.

## Result

Initial inventory: 250 shared items are A strict-correct/B strict-wrong; all occur in C, which is correct on 78 and wrong on 172. Exact official prompts and fixed token IDs were frozen for 16 representative cases.

Matched BF16-KV/no-Radix capture: llama.cpp and stock SGLang agree on first next-token top-1 for 16/16; mean top20 overlap 18.75/20 and mean absolute logprob delta across common top20 tokens 0.2105. Across 512 generated positions, top-1 agrees at 468/512; 12/16 32-token greedy trajectories match exactly (mean common prefix 28). With T018 FP32 Linear Oracle, llama.cpp-vs-oracle top1 is 16/16, mean top20 overlap 19.3125 and mean common-token |Δ| 0.1067; oracle greedy trajectory agrees exactly for 14/16. Oracle improves the comparison but neither establishes full-logit equivalence nor isolates a defective operator.

Optimized C prompt-only matrix (16 prompts, identical input IDs, BF16 KV/no Radix, zero cached tokens) completed c1/c32 eager and c1/c32 decode Graph with prefill graph disabled. All optimized-C pairings match top-1 16/16. Mean top20 overlap/common-token |logprob delta|: c1 eager vs c32 eager 19.625/0.05549; c1 eager vs c1 graph 19.6875/0.05389; c1 eager vs c32 graph 19.5625/0.06332. Against stock BF16, the four cells each match top1 16/16, mean overlap 18.75–18.875 and mean |Δ| 0.21199–0.22241. Thus this sample does not support a mode-specific c32/graph defect. It is limited to first-token top20, not full-vocabulary distributions.

The c32 diagnostic required `chunked_prefill_size=0`; c32+8192 chunk yielded Gemma SWA pool cap 49,217 tokens (~15.02 GiB), exceeding 14.80 GiB available. With chunking disabled, pool initialization succeeded; `SGLANG_GEMMA4_SWA_POOL_TOKENS` did not override the derived cap and was not used in successful results. One early c1 matrix capture included the four-token teacher-forced suffix; it is explicitly superseded by the prompt-only cell. All runs exited cleanly and GPU lock is free. No code defect was isolated; no production patch and no 840-item rerun are justified. T021 itself remains DONE and unchanged.

## Remaining

None within the authorized diagnosis: no specific production defect was isolated. Full-vocabulary/per-position logits were not captured, so do not claim full-logit equivalence. Reopen only if stronger evidence identifies a specific operator or defect; then retain official prompts/scorer and paired common-840 acceptance unchanged.
