# Stagefix diagnostic run disposition — 2026-12-08

Artifacts (all outside Git): `/data/sglang-hicache/gemma4-12b/runs/layer0-qkv-fallback-20261208T072723Z/` and `/data/sglang-hicache/gemma4-12b/runs/layer0-qkv-stagefix{,2,3,4}-*/`.

- `fallback` captured 1476-token fixture history-0 and returned 202022. It predates accurate boundary metadata and distinct attention tensor labels; QKV CPU FP32 comparison completed but is a baseline only: relative L2 0.0115024, RMSE 0.392212, max 5.68240. Each Q/K/V loaded packed shard matched its GGUF bytes exactly.
- `stagefix` failed readiness because the diagnostic code moved the QKV call into a conditional, leaving `qkv` unbound for forwards without the request allowlist. Server traceback preserved in `layer0-qkv-stagefix-20261208T080019Z/logs/server.log`.
- `stagefix2` failed the request because an instrumentation-only cat mixed 2-D Q with 3-D K/V. Traceback preserved in `...stagefix2-20261208T080645Z/logs/server.log`.
- `stagefix3` completed the fixed history-0 request, but audit showed boundary and QKV captures had different IDs; both independently generated metadata. It is not suitable for boundary-vs-QKV paired evidence.
- `stagefix4` completed the fixed history-0 request and has one common capture ID `738d854c5f7047b89fd073c7d993d8c3` for boundary input/output, normed QKV input/raw projection, post-norm, RoPE, attention heads/flat, and O projection. Every such JSON metadata record has RID `m02-layer0-20261208T081633Z`, positions 0..1475, mode 1. CPU FP32 comparator then passed capture-ID/RID/row validation and again yielded rel-L2 0.0115024, RMSE 0.392212, max 5.68240. The CPU FP32 comparison does not match production activation quantization and is not a QKV verdict.

## Oracle investigations

`/tmp/check_mmvq_q8_reference.py` and `/tmp/check_mmvq_sample.py` are temporary, uncommitted scripts. The first exact Q8_1 reconstruction attempt was wrong (relative L2 1.0966) and must be ignored. The second mimicked the Q4_0 `vdr=2` low/high nibble dot and Q8_1 half scales/sums on 9 selected rows (positions 0,1,31,32,511,512,1023,1024,1475); it yielded rel-L2 0.003155, RMSE 0.09268. This is **not accepted as an oracle**: it may still disagree with kernel's `threadIdx.x`-dependent indexing/reduction order and output dtype rounding. Source: `quantize_q8_1.cuh`, `vecdotq.cuh`, `mmvq.cuh`; production dispatch is `gguf.py:gguf_linear_forward` (M=1476 uses MMQ, not MMVQ; the current sampled computation assumes the MMVQ dot layout, which is itself invalid for the captured M=1476 route).

Q/K fused RMSNorm was previously checked against an approximate FP32 formula, but that formula did not faithfully model bf16 intermediate rounding or use weights copied from the strict shared capture metadata (stagefix4 had no q/k norm weights in the boundary-created metadata). Do not call those earlier small-error numbers acceptance. Repair metadata and rerun formulas using pre-norm BF16 tensors, exact weights/epsilon, head layouts and output dtype.

## Next

1. Use shared capture metadata, now extended with q/k norm weights and epsilon, and compare Q/K/V fused norm to a faithful BF16-aware independent formula; reshape K/V before row comparison.
2. For Layer-0 QKV at M=1476, reproduce the *actual MMQ* route (not MMVQ) or invoke the real production kernel with the captured normed input and same packed weight, then compare with a well-defined CPU oracle with calibrated quantization/output tolerances. Re-check actual input/weight dtype and route from logs/runtime metadata.
3. Add exact stage output captures at the end of the whole decoder block and preserve shared capture ID metadata. Compare the boundary input → normalized attention input; then QKV → norm → RoPE. For attention, use a real independent causal attention reference with captured cache/positions/mask semantics, or avoid claiming a verdict. Continue through FFN only after validated stage contracts.
4. No root cause or production defect has been established. Frozen-capacity end-to-end correctness is still FAIL (`01111111`); downstream optimization, quality and performance acceptance remain gated.
