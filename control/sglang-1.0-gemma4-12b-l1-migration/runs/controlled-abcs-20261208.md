# Controlled A/B/C Gemma4 short-request diagnosis (2026-12-08)

## Protocol and fixed input

- Test branch: `v1.0-3090-gemma4`; runner/report commits pushed: `20581cb5c8`, `50c0aefe39`, `9be41028f4`, and `3c8618e434` (latest observed head). No production arithmetic changes.
- GGUF SHA256: `93567e57a8fe10b23569b9d9ec38cd005deedf71e29477c421a4b83f418a538b`; kernel library SHA256: `4e8c8618a2762756f56352a4827a662120008ac2662952b3b56e80d9f633f9e0`.
- Fixed prompt IDs `[818, 5279, 529, 7001, 563]`, greedily generate 1 token. This five-token prompt produced the historical eight-token looping response `01111111` in older run, but this one-token controlled test does not replay all 8 generated positions. A full logits vector is collected for the controlled request; do not conflate request histories.
- Each arm runs alone under `/tmp/f1-r16b-gpu-exclusive.lock`, TP1 Triton, `.96` memory fraction, exact Full/SWA capacity settings, graphs disabled, Radix disabled, one running request, same model/library. Target RID is allowlisted for runtime capture. Large tensors stay under `/data/sglang-hicache/...`, outside Git.

## Arms and evidence

| Arm | Linear route | KV | Status |
|---|---|---|---|
| A | Native GGUF route (`SGLANG_GGUF_EXACT_LINEAR=0`) | FP8 E5M2 | PASS as diagnostic execution: generated `[236770]`; top-10 logits captured. Run `/data/sglang-hicache/gemma4-12b/runs/controlled-A-20261208T091500Z/`; exact logits `tensors/0e932c3e-000119-next-token-logits.pt`. Top IDs/logits: 236770/27.01581, 236771/25.65441, 236800/24.61488, 236761/23.92457, 236778/23.92457, 236810/23.92457, 236812/23.55075, 236828/22.47211, 236825/22.36170, 236819/22.13673. Top-1 margin 1.36140. 48 layer boundaries and layer0 stage tensors saved. Per-call native kernel dispatch was not independently inventoried; code conditions imply M=5 Q4_0 uses MMVQ (`mmvq_safe=6` for row count<=5120), but report this as source-derived expectation, not telemetry. |
| B | `SGLANG_GGUF_EXACT_LINEAR=1`: CPU GGUF dequant + FP32 CUDA GEMM, cast to activation dtype | FP8 E5M2 | Initial run `/data/.../controlled-B-20261208T092000Z/` loaded and serviced startup, then detokenizer heartbeat remained stale and it was terminated at 4m50; no target tensors/logits. Retry `/data/.../controlled-B-20261208T094000Z/` failed before launch due shell quoting syntax error; artifacts preserved. Third run `/data/.../controlled-B-20261208T101000Z/` was rejected by a stale queue wrapper before service start (status 75, lock busy); no GPU was used by that attempt. A corrected launch is queued behind C at `/data/.../controlled-B-20261208T101000Z/`. |
| C | Same diagnostic replacement | BF16 | Completed target request: generated `[236770]`, complete logits at `tensors/6adb26f7-000120-next-token-logits.pt`. Full capacity was not possible: BF16 pool profiling restricted Full to 166,522 (target 1,146,880), while SWA was 40,960; therefore this is a short-request diagnostic only, not frozen-capacity validation. C/A top-1 agree but margins differ (C 0.53288, A 1.36140); max logit delta 6.61356, RMSE 1.15402, relative L2 0.23497, cosine 0.97440. C evidence `/data/sglang-hicache/gemma4-12b/runs/controlled-C-20261208T092000Z/`. Server wrapper exited 0; post-run GPU was 1 MiB, service port closed. |

B is an expensive diagnostic intervention across every quantized dense linear, not only the matrix kernel; it changes weight dequant/accumulation precision and output rounding. Use outcome only to prioritize, not as a proof of a single MMQ defect. C additionally changes KV dtype and attention numerics.

## Historical comparison and limits

- Earlier exact five-ID diagnostic at `control/.../runs/one-token-20261207T120043Z/` generated `[236770]` and includes full logits in its `runtime-tensors` snapshot. That supports stable one-step output on this short input but is not the older eight-token sequence.
- The frozen-config run `control/.../runs/load-20261206T165037Z/completion.json` generated `01111111` over 8 outputs. Its first five prompt IDs match, but subsequent decode history differs and that run lacks full logits; it is not a like-for-like logits comparator.
- C and A agree on argmax but full logits differ materially despite the same short input; however C also lacks the frozen Full capacity. This does not support a simple “BF16 KV recovers” interpretation. A/B recovery vs A would implicate quantized-linear arithmetic/load conversion broadly; C improvement beyond B would point toward KV/attention precision; all failing would prioritize loaded weights, norm/scalars, RoPE, residual stages or LM head. None of these are proof without request-matched stage comparisons.

## Disposition

A and C are diagnostic evidence, not model acceptance. B has no valid outcome yet; its corrected attempt is queued at `/data/sglang-hicache/gemma4-12b/runs/controlled-B-20261208T102000Z/`. No production math repair is justified. Frozen-config correctness remains FAIL, and graph/eager/cache/quality/performance acceptance remain gated. Continue the bounded B arm, then compare complete logits/top-k/margins and request-matched stage tensors; pursue another full capacity approach only if the FP8-vs-BF16 contrast remains causally useful. Preserve all runs and artifacts.
