# Layer-0 operator audit — 2026-12-08

## Run identity and strict pairing

- Latest bounded request artifact: `/data/sglang-hicache/gemma4-12b/runs/layer0-qkv-operator-20261208T083053Z/`.
- Frozen model SHA256: `93567e57a8fe10b23569b9d9ec38cd005deedf71e29477c421a4b83f418a538b`.
- RID `m02-layer0-20261208T083053Z`; output `[202022]`; 1476 prompt tokens. Mode `1`, positions 0..1475.
- Shared capture ID `7637bc697483493dbb8ad538bd4e73ef` across Layer-0 boundary input/output, QKV normed input/raw output, Q/K/V post-norm, Q/K post-RoPE, attention heads/flat, O projection and block output.
- Large tensors remain outside Git. Service exited, GPU 1 MiB / 0%, port closed, designated lock free.

## Validated checks

- Q/K/V Q4_0 weight payloads remain byte-equal to corresponding source GGUF shards (see strict comparator report `.../qkv-cpu-fp32-oracle.json` in stagefix4; same exact source and packed spans in current operator run).
- QKV input is `[1476,3840]`, raw output `[1476,8192]`; Q/K/V are in logical shard order.
- Current production linear dispatch in `python/sglang/srt/layers/quantization/gguf.py` selects MMVQ only when `x.shape[0] <= mmvq_safe`; for standard quant types and rows>5120, `mmvq_safe=2`; these 1476-token Q/K/V projections therefore select `ggml_mul_mat_a8` (MMQ), not `ggml_mul_mat_vec_a8` (MMVQ).
- Captured Q/K fused RMSNorm compared to an independent FP32 formula using captured raw QKV and the exact same serialized weights/eps, with output rounded to BF16. Q: RMSE `5.3765e-6`, max abs `0.0078125`; K: RMSE `1.4069e-6`, max abs `0.00048828125`. Shapes and per-head RMSNorm semantics are respected. The reported cosine >1.0 is float accumulation/rounding behavior and not interpreted.
- Position 0 is a direct RoPE identity check: captured post-RoPE Q and K exactly equal post-norm Q and K (max delta and RMSE both 0). This does not verify all nonzero positions or independently validate RoPE tables.
- Captures expose attention heads `[1476,16,256]`, flattened attention `[1476,4096]`, O projection `[1476,3840]`, block output `[1476,3840]`. This is stage visibility only, not an independent attention/FFN oracle.
- The strict CPU FP32 GGUF projection baseline (same 1476 input rows and correct packed layout) yields rel-L2 `0.0115023693`, RMSE `0.392211795`, max abs `5.68240356`. It is not a pass/fail because it omits production activation quantization and MMQ accumulation semantics.

## Invalid oracle attempts — explicitly discarded

- `/tmp/check_mmvq_q8_reference.py` had an early invalid implementation with rel-L2 `1.0966`; ignore.
- `/tmp/check_mmvq_sample.py` reported rel-L2 `0.003155` for nine selected rows using an MMVQ-like Q4_0/Q8_1 calculation. It is not valid for the M=1476 full-prefill capture, whose production route is MMQ. Do not use it to assess QKV correctness.

## Next bounded diagnostic

1. Use the production MMQ kernel directly on the captured normed input and exact loaded packed QKV weights, then compare to the captured raw output for selected positions and all output columns. Run under `/tmp/f1-r16b-gpu-exclusive.lock` with a durable bounded artifact directory. Ensure the rerun uses the exact diagnostic source and library hashes and compare in the same output dtype.
2. Cross-check MMQ output with a CPU reference implementing source-defined Q8_1 quantization, Q4_0 nibble decode, exact per-block scale/sum correction, MMQ tile indexing/reduction, and final BF16 output; validate on tiny hand-constructed quant blocks before accepting.
3. If MMQ agrees, the QKV linear stage passes and continue same-input Norm/RoPE, then implement an independent causal attention oracle matching actual KV/mask/window positions before claiming attention status. If it does not, isolate MMQ vs source-dequant GEMM and fix only a proven defect.
4. Full frozen-config end-to-end correctness remains FAIL (`01111111` in prior acceptance run); no root cause is identified. Do not resume Humming, CTA2, fused Q6_K head, FA2, quality or performance acceptance yet.
