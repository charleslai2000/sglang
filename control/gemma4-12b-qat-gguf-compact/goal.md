# Goal — Gemma4 12B QAT Q4_0 compact deployment

## Outcome

Serve `google/gemma-4-12B-it-qat-q4_0-gguf` (official QAT Q4_0 GGUF) as a single-card
RTX 3090 text inference service on this SGLang HiCache fork: weights loaded compactly from
the GGUF, W4A16 GEMM through Humming where the quantisation semantics allow it, FP8 E5M2 KV,
Full/SWA pools sized to the targets below, decode CUDA graph to batch 32, and the complete
three-tier HiCache (L1 device / L2 host / L3 extent storage).

## Targets

| item | target |
| --- | --- |
| Full KV pool | 1 146 880 tokens |
| SWA KV pool | 40 960 tokens |
| KV memory budget | 15 GiB |
| max running requests | 32 |
| decode CUDA graph | batch 32 |
| attention | FP8 Triton, plus FA2 Forward-level plan reuse and bounded sub-batch |
| cache tiers | L1 + L2 + L3 extent, independent namespace for the 12B |

## Correctness

- every required weight is loaded exactly once, no duplicate resident copy, no full-precision
  expansion of the quantised checkpoint;
- Q4_0 → Humming conversion (if used) is verified against an independent FP32 dequantisation
  oracle and against llama.cpp Q4_0 semantics; the checkpoint's quantised values and scales
  are never re-quantised, lowered in precision, or silently rescaled;
- logits, greedy output and long-context / Full-vs-SWA / concurrency behaviour are correct,
  and CUDA graph capture/replay matches eager;
- L1/L2/L3 restore, including a cross-process cold L3 restore, works.

## Constraints

- Reuse upstream Gemma4 Unified / GGUF loader code and the existing HiCache, quantisation and
  telemetry frameworks; no new kernels, no re-implementation of HiCache or the quantisation
  framework.
- Attention geometry, KV-owner and shared-buffer assumptions must be re-derived for the 12B;
  E4B's GQA/owner/buffer-token numbers do not carry over.
- Capacity shortfalls are reported with their actual value and memory cause; they are never
  hidden by shrinking the target pool.
- GPU work uses the project exclusive lock (`/tmp/f1-r16b-gpu-exclusive.lock`), bounded runs and
  durable output directories.

## Completion

A single acceptance report (Markdown) covering actual capacity, correctness evidence,
performance (c1/c8/c16/c32 plus the frozen C-8 and long-context workloads), hardware
utilisation, remaining issues, commit SHA and remote-sync state.

## Related prior results

E4B stage is frozen at tag `gemma4-e4b-3090-optimized-v1.0` (commit `483fa08483`): C-8 L1-only
788.10 TPS, three-tier 657.38 TPS, long context 138.40 TPS, Full KV 1 443 628 / SWA 65 536
tokens, components Humming + FA2 bounded sub-batch. That baseline is the comparison point for
the 12B numbers; it is not re-certified here.
