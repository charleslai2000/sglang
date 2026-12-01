# Goal — Gemma4 12B L1-only compute performance

## Outcome

Measure and explain the **L1-only** (no host tier, no extent storage) serving performance of the
12B QAT Q4_0 GGUF deployment on one RTX 3090, with the compute optimisations that are already
accepted (Humming W4A16, FA2 ragged extend with bounded sub-batch, chunked tied LM head), and with
a per-kernel decomposition of the measured decode Forward taken from **native CUDA-graph time**.

Two workloads, both on official SGLang benchmark clients:

1. `bench_one_batch` / `bench_one_batch_server`: real **batch-32 decode** at 1K, 8K, 16K and 30K
   context.
2. `bench_serving`: standard **c32** service at 64→256 and 1024→256 tokens, ≥320 requests, fixed
   lengths, `--request-rate inf`, all-warm prefix cache, no multi-turn history.

## Scope

- L2 (`--hicache`/host) and L3 (extent storage) are **off** in every cell. No eviction, extent,
  WAL or persistence work.
- KV capacity is a **tunable**, not a target: the 1,146,880-token Full pool may be reduced so the
  b32 / 30K cells fit, provided the reduction is stated per cell with the measured value.
- Fix only defects that the measurements prove (execution path, batching, scheduling). No new
  algorithms, kernels or cache mechanisms.

## Out of scope

- T019 caching tiers; that goal is paused and its frozen configuration is not re-certified here.
- Any change to the quantisation semantics or to the checkpoint weights.

## Completion

One Markdown report containing: the official numbers per cell, the graph-time decomposition
(Humming GEMM / Full attention / SWA attention / LM head / other) with the method that produced
them, every pool value actually used, the list of proven defects fixed with before/after evidence,
and the V100 `E057`/`E061` kernel-source handoff for the TileLang port (or a recorded, evidenced
statement that those artefacts are unreachable).
