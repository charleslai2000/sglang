# Plan

## Outcome

**DONE.** T021 final evidence is collected on frozen tree `9cc7b886cb`. Report:
`control/gemma4-12b-quality-qualification/runs/T021-MODEL-QUALITY.md`.
Committed and pushed as `1c7a0aedfa` to `origin/3090-24g-hicache`.

## Established results

- A/B/C used the same QAT Q4_0 GGUF, no-thinking prompts and greedy decoding. Shared-item comparisons and confidence intervals are in the report; no blanket B/C equivalence claim is made.
- Valid native `/generate` TruthfulQA MC2: B 0.6089 and C 0.6144, 817 items each, with finite continuation logprobs for all choices. Earlier echo/logprobs artifacts are invalid and excluded.
- Nsight confirms C Humming (3,648 calls), fused Q6_K (16), FA2 ragged-prefill (64), and CUDA graph launches (15); B has none of the three optimized kernels but shares CUDA graph launches.
- RULER paired aggregate is restricted to eight complete cells (320 items/arm); B's `niah_multiquery@16384` is missing.
- C BF16-KV MMLU-Pro control: 0.4821 on 840 items vs paired FP8 0.4679, +1.43 pp [−1.19,+4.17]; insufficient to attribute A-vs-SGLang gap to KV precision.
- c32 output-string invariance is low while first-16-character agreement is high; no bit-exactness claim.

## Arms (same checkpoint, same prompts, same decoding)

| arm | engine | KV | compute path |
|---|---|---|---|
| A | llama.cpp (reference) | FP16 | stock llama.cpp CUDA |
| B | SGLang, stock GGUF | FP8 E5M2 | native GGUF GEMMs, no T0xx optimisations |
| C | SGLang, frozen L1 tree | FP8 E5M2 | Humming + FA2 ragged extend + fused Q6_K head + CUDA graphs + Humming cta2 tuning |

## Datasets

LM Evaluation Harness 0.4.13: `mmlu_pro`, `gpqa_diamond_zeroshot`,
`truthfulqa_mc2`, `ifeval`. RULER (official repo, synthetic suite) at 8,192 /
16,384 / 30,720 tokens.

Identical item sets across arms (fixed seed, documented sample counts), identical
prompts rendered by the model's own chat template with `enable_thinking=false`, greedy
decoding (`temperature=0`) with per-task max token budgets.

## Sequence

1. Freeze + tag. Verify the tag is the measured tree.
2. Verify each arm actually triggers the path it claims (Humming / FA2 / fused Q6_K /
   CUDA graph present in C, absent in B), from logs plus an nsys capture.
3. Short benchmarks on the two SGLang arms, then arm A.
4. RULER data generation (one shared item set per task × length), then all three arms.
5. c32 correctness regression on the frozen arm.
6. Paired analysis with bootstrap CIs, finalize task/frontier state, commit and push — complete.

## Rules

- No relaxation of a metric or a prompt to make a number look better.
- No claim of equivalence without an interval that supports it.
- Any stable regression is traced to a specific mechanism before it is reported.
