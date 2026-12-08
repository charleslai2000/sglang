# T021.2 v1 exact-history replay reassessment

## Run identity

- Target: official SGLang v1.0 migration worktree, branch `v1.0-3090-gemma4`.
- GGUF SHA256: `93567e57a8fe10b23569b9d9ec38cd005deedf71e29477c421a4b83f418a538b`.
- Explicit SM86 GGUF library: `common_ops.so`, SHA256 `4e8c8618a2762756f56352a4827a662120008ac2662952b3b56e80d9f633f9e0`.
- Frozen profile: FP8 E5M2 KV, Triton attention, `mem-fraction-static=.96`, Full target 1,146,880, SWA 40,960, chunk 2048; graphs, radix, Humming and FA2 disabled.
- Exact history SHA256s are in `run-manifest.json`. Runtime snapshots are in `runtime-tensors/`; original wrapper and intent in the parent run directory.

## Replay evidence

All three archived token ID lists were sent unchanged through native `/generate input_ids`, with exactly corresponding `positions=0..N-1` in the captured model forward. Each fixture's final-prefill token was captured at the declared row, and output logits were captured from that request. Generated IDs: biology 202022, chemistry 107, law 14421. Against old C aligned logits, FP64 cosine is 0.997997/0.998140/0.998350, relative L2 0.06663/0.06117/0.05938, max abs delta 2.530/1.345/2.917; argmax is identical in each case. These are historical-reference comparisons, not an independent correctness pass.

## B index correction

Initial comparison accidentally used the C7 output filename indices for B. The stock-B captured logits map history 0/2/14 to files 2/3/4 respectively, as independently verified against the stock-B `full-logits.json` case argmax IDs (202022/107/12882). The corrected script and JSON now use this mapping. Do not interpret the old-C subset as a stock-B correctness result.

## Boundary mismatch discovered

The captured T021.2 C vectors (`full-logits.<history>.layer_XX.npy`) are 48 boundary vectors of shape `(3840,)` and document them as final-token per-layer outputs. The v1 probe initially sampled the last row of the *current extend chunk* (`sum(extend_seq_lens)-1`), not the final prompt row when SGLang chunked prefill resumed after a prefix. For each v1 request, layer output snapshot shape is `(1,3840)` even though the captured full input has 1476/1715/1481 rows, demonstrating that the selected output is a last-chunk row, not necessarily the full-history final position. The row selector has since been corrected to `sum(previous chunk lengths) + extend_prefix_len + extend_seq_len - 1`, but this edit is not yet replay-validated. Prior layer metrics and “layer 10 is first anomaly” conclusions are therefore invalid and must not be used. The only valid conclusions from that first replay are exact IDs/positions and output logits/argmax.

## Status and next action

No first anomalous layer is established. Replay the three histories after validating the corrected final-prompt-row selector; inspect metadata and confirm probe positions equal `N-1`. Then compare aligned layers with FP64 rel-L2/cosine/max_abs. Historical B/C boundaries remain references, not an oracle. Independently validate any candidate with actual layer inputs, actual GGUF weights and an independently computed operation. Correctness remains open; Prefill/eager Decode/Graph Replay acceptance and performance/quality tracks remain gated.
