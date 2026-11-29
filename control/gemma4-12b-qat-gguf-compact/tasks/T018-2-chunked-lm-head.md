# T018.2 — Batched LM head optimisation

Baseline `af56f6bc70` (T018.1 closed; SWA FlashInfer decode stays off). Target: the
tied LM head only, with the checkpoint as the only resident weight copy.

## Scope

1. Establish the head's real GGUF type, weight size and current GEMM dispatch — do
   not assume Q4_0.
2. Reuse `ggml_dequantize` + BF16 cuBLAS GEMM, dequantising 8,192 head rows at a
   time into one shared, sequentially reused ~60 MiB temporary buffer.
3. Keep the quantized weights as the only resident copy: no requantisation, no int8
   activation quantisation, no KV pool reduction.
4. Prove it at b32 first: head cost from 12.85 ms to under 8 ms, counting every
   dequantisation, GEMM and logits write. Close the candidate if there is no net gain
   instead of searching parameters.
5. If it wins: full decode-CUDA-graph integration, FP32-oracle numerical check, b16 /
   b32 acceptance and the matching service throughput cells. Small batches keep the
   incumbent path.

Out of scope: attention, Humming, the three-tier cache, any other linear.

## Result

Kept, default on (`SGLANG_GGUF_CHUNKED_LMHEAD=1`, decode batches 16–64). The head is
Q6_K (262,144 × 3,840, 825,753,600 B) and today dispatches to `ggml_mul_mat_a8`, which
streams it at 63 GB/s. Chunked dequant + bf16 GEMM reaches 6.13 ms at b32 against
13.06 ms (2.13×, target < 8 ms), the whole b32 decode step drops 34.90 → 28.32 ms
under the production graph with the KV pool unchanged, service c32 goes 222.28 →
243.63 TPS (+9.6 %), and the new arithmetic is 2.2× closer to an FP32 oracle than the
int8-activation MMQ kernel. Evidence: `runs/T018.2-CHUNKED-LM-HEAD.md`.
