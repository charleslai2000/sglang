# T021.2 same-history replay — RCA disposition

## Verified replay

The fixed probe was rerun with the three frozen T021.2 histories. Inputs equal the fixture token IDs; positions are sequential and end at the final token (1475, 1714, 1480); all 48 layer output tensors for each prompt contain the selected final row (shape `(1,3840)`). Completion IDs remain 202022/107/14421. The wrapper reaped the server; post-run GPU was 1 MiB/0% and the exclusive lock was available.

## Boundary comparison (reference only)

Full FP64 per-layer `rel_l2`, cosine and max-abs for all histories and archived stock-B, C-BF16 and C-r7 vectors are in `same-history-layer-comparison.json`. Against stock-B, mean rel-L2 layers 0–12 is 0.633–0.674; layers 13–46 is 0.233–0.243; final layer 47 is 0.045–0.072. Largest rel-L2 is layer 10 (0.871–0.921), reproduced by all three archived B/C arms. This repeatable cross-engine boundary pattern does not establish a v1 defect or an earliest erroneous operation. T021.2's independent protocol replay report says native OFF answers are 32/32 on both engines at 4096, sequences diverge, and no computation defect was demonstrated; its conditional blind layer-11/13 oracle was explicitly not triggered. Preserve that qualification: these v1-vs-old layer distances are not a correctness oracle.

## Independent checkpoint projection calculation

`oracle-layer0-q.json` records independent CPU GGUF Q4_0 dequantization and FP32 GEMM from the exact final-token layer-0 input. The `(1,4096)` Q projection reference was computed successfully, but the runtime probe captures only the complete post-layer `(1,3840)` residual boundary, not the internal Q projection. Therefore there is no output-to-output comparison: this calculation does not validate or invalidate the loaded projection and is not evidence of a defect. No captured internal tensors expose the matching output. The same limitation applies to attention/MLP sub-operations.

## Decision

No first anomalous layer/operator is established. No production code change is justified from these boundary differences. Keep correctness status FAIL based on prior frozen-config token-soup generation; Humming, CTA2, fused Q6_K head, FA2, quality acceptance and matched T020 performance remain gated. T021.2's own causal assessment explicitly advises against a blind layer oracle without a demonstrated residual compute gap. The next valid oracle must have a concrete causal target (or a reproduced same-engine correctness failure), and capture matched internal input/output for an actual operation. Any hook must remain opt-in, graph-safe and diagnostic-only. Current evidence establishes path/trajectory differences only.
