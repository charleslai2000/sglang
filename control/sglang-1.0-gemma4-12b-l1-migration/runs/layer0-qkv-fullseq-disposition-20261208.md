# Layer-0 full-history capture disposition — 2026-12-08

## Run

- Bounded TP1 eager run, no external hooks, frozen GGUF `93567e57a8fe10b23569b9d9ec38cd005deedf71e29477c421a4b83f418a538b`.
- Artifact directory: `/data/sglang-hicache/gemma4-12b/runs/layer0-qkv-fallback-20261208T072723Z/`.
- Submitted exact fixture `history-0.ids` (1476 tokens); request returned output `[202022]`.
- RID `m02-layer0-20261208T072723Z`; Layer-0 QKV capture ID `61b867a1b22843c8817c1152c166461b`; mode `1`; positions 0..1475; input `[1476,3840]`, raw QKV `[1476,8192]`.
- Capture includes Q/K/V post-norm, Q/K post-RoPE, attention output (pre/post flatten were saved under the same label in this run), O projection output, and selected layer boundaries.
- Service exited, GPU reports 1 MiB/0%, port is closed, exclusive lock is free.

## Disposition

The existing comparator now gets past its invocation/RID/shape metadata check but rejects the full-history capture because it assumes exactly one position. This is a comparator limitation, not a model failure. Do not report the CPU FP32 projection comparison as complete. Correct the comparator to validate `len(positions) == token_rows`, then report both all rows and prefill chunk/position ranges. It must not silently reduce to one row without naming that row.

A standalone Q8_1 reconstruction that incorrectly assumed MMVQ was used at M=1476 is invalid (M=1476 follows the MMQ path under `gguf.py`). Another MMVQ-specific row sample (relative L2 `0.00315`) is also invalid for the full-prefill capture. CPU FP32 dequant-GEMM remains a baseline, not a matched production oracle. The actual MMQ path and its CUDA Q8_1/packed-tile indexing must be modeled before judging the QKV discrepancy.

## Next

1. Update the comparator to accept multirow captures, assert positions/token-row alignment, verify one shared capture ID and RID, and calculate row/chunk metrics without independently glob-pairing tensor files.
2. Implement faithful Q4_0 block decode plus Q8_1 quantization and dot-product oracle from source semantics; first validate that oracle on small hand-checkable blocks, then compare all 1476 captured rows. The CPU FP32 baseline has now completed: relative L2 0.01150, RMSE 0.39221, max absolute 5.6824 across 1476 rows; all Q/K/V source payloads are byte-equal to GGUF. This is an expected-contract question, not a demonstrated failure.
3. Fixed duplicate attention output labels (`layer0-attn-output-heads` and `layer0-attn-output-flat`) and established one shared capture ID across Layer-0 boundary, QKV, norm, RoPE, attention and projection stages. The latest verified run is `layer0-qkv-operator-20261208T083053Z`, capture ID `7637bc697483493dbb8ad538bd4e73ef`; all request-bound metadata uses RID `m02-layer0-20261208T083053Z`, 1476 positions 0..1475, mode 1. The latest run stores Q/K RMSNorm weights/eps and Layer-0 block output. At position 0, captured Q and K post-RoPE exactly equal post-norm values (max delta 0). Q/K fused norm was recomputed from the captured raw QKV (BF16) and same metadata weights, then rounded to BF16: Q RMSE `5.38e-6`, max `0.0078125`; K RMSE `1.41e-6`, max `0.0004883`. Cosine values from PyTorch exceed 1 due to BF16 dot-product rounding and are not a bounded metric. These results support, but do not replace, a complete RoPE oracle.
4. Continue operator-by-operator through attention and FFN only after matched QKV comparison is interpretable. No production math defect established; end-to-end correctness stays FAIL/gated.

The failed first wrapper attempt at port 30232 died before a client request and is not evidence. Its service was cleaned up. The successful run above used an explicit client request after readiness.
