# Controlled A/B/C Gemma4 short-request diagnosis (2026-12-08)

## Protocol and fixed input

- Branch `v1.0-3090-gemma4`; latest pushed commit `a18bc8a8493132bffe614641eb72e79a70451952`. Diagnostic runner/report commits were pushed; no production arithmetic changed.
- GGUF SHA256 `93567e57a8fe10b23569b9d9ec38cd005deedf71e29477c421a4b83f418a538b`; explicit SM86 library SHA256 `4e8c8618a2762756f56352a4827a662120008ac2662952b3b56e80d9f633f9e0`.
- Fixed IDs `[818, 5279, 529, 7001, 563]`, greedy one-token generation. This exact short prompt had historically been expanded into `01111111`, but the controlled run asks for only the next token; this is not a full eight-token replay.
- Arms use TP1 Triton, `.96` memory fraction, requested Full/SWA targets, graphs and Radix disabled, one active request. Each run owns `/tmp/f1-r16b-gpu-exclusive.lock`; target RID is allowlisted. Full logits and per-layer boundaries are captured. Large tensors stay outside Git when under `/data`.

## Results

| Arm | Linear path | KV | Result |
|---|---|---|---|
| A | Native GGUF (exact-linear off; source dispatch implies 5-row Q4_0 MMVQ, not independently traced) | FP8 E5M2 | Output `[236770]`. Run `/data/sglang-hicache/gemma4-12b/runs/controlled-A-20261208T091500Z/`; logits `tensors/0e932c3e-000119-next-token-logits.pt`. Top-10 IDs/logits: 236770/27.01581, 236771/25.65441, 236800/24.61488, 236761/23.92457, 236778/23.92457, 236810/23.92457, 236812/23.55075, 236828/22.47211, 236825/22.36170, 236819/22.13673. Margin 1.36140. |
| B | `SGLANG_GGUF_EXACT_LINEAR=1`, CPU GGUF decode + FP32 CUDA GEMM then activation-dtype cast (all quantized dense linears) | FP8 E5M2 | Completed at current branch source, head captured in run intent `3c8618e434...`; run `control/sglang-1.0-gemma4-12b-l1-migration/runs/controlled-B-20261208T092003Z/`. Output `[236770]`, complete logits `tensors/e29c0e17-000119-next-token-logits.pt`; top-10 and all metrics exactly equal to C below for the serialized tensor files. B/A comparison: argmax equal; B top-1 margin 0.532877; max absolute logit delta 6.61356, RMSE 1.15402, relative L2 0.234970, cosine 0.9744035. Request latency 76.55 s. This arm was expensive and initially saw stale detokenizer heartbeats, but eventually completed; server was reaped, post-run GPU 1 MiB, lock free. |
| C | Same exact-linear path as B | BF16 | Completed at head `9be41028f4...`; run `/data/sglang-hicache/gemma4-12b/runs/controlled-C-20261208T092000Z/`. Output `[236770]`, logits `tensors/6adb26f7-000120-next-token-logits.pt`. BF16 cache profiling could allocate Full only 166,522 tokens versus frozen requirement 1,146,880; SWA=40,960. Thus diagnostic short-request only, not capacity acceptance. Margin 0.532877; max delta/RMSE/relative-L2/cosine vs A identical to B values above. Server exited cleanly and GPU was idle. |

A comparison helper is `runs/compare-controlled-logits.py`; invoke with the M02 venv Python from repo root.

## Interpretation and exclusions

- B did **not** recover the next-token argmax vs A. Its full logits differ substantially, but its top token remains `236770`. This does not support the narrow claim “quantized MMVQ/MMQ caused the wrong generated token” on this short input. However B replaces all GGUF dense linears, changes weight dequantization, accumulation precision and activation rounding; it is not an isolated MMQ kernel oracle.
- C has the same top token and its saved logits match B exactly, even though the KV dtype differs. That fails to show an additional BF16-KV recovery; C also lacks the frozen Full capacity. The diagnostic cannot isolate KV as causal.
- The same short five-token history and one-token outputs do not reproduce the eight-token continuation `01111111`. The historical run `control/.../runs/load-20261206T165037Z/completion.json` stores eight output IDs but no logits; it is not a like-for-like comparator. A previous exact five-ID one-token run also returned `[236770]`.
- Full-logit equality of B/C should be treated as evidence from these captures; because both use the same exact-linear route and prompt with different KV capacity/dtype, it does not establish equality of model state or service acceptance. Compare request-matched layer/stage tensors before causal attribution.
- No production arithmetic repair is justified. No first erroneous operator or root cause has been established. Frozen-config end-to-end correctness remains **FAIL**; Prefill/eager Decode/Graph Replay, cache capacity, targeted quality, and performance acceptance remain gated.

## Next actions

1. Verify B/C per-layer stage snapshots agree at the same request RID, especially attention outputs, then inspect loaded weights, norm/scalars, RoPE and LM head against the exact old eight-token failure history.
2. For the real `01111111` reproduction, capture prompt plus all generated token IDs and full per-step logits on current HEAD; do not use only the five-token prefix as a substitute.
3. Do not restore or accept Humming/CTA2/fused head/FA2 quality/performance until correctness is independently established. Keep all large tensors outside Git and preserve the untracked diagnostic artifacts.
