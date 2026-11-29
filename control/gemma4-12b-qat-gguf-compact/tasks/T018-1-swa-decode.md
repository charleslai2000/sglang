# T018.1 — Gemma4 12B SWA decode acceleration

Baseline `abeae55c14` (T018 accepted, Humming kept). Scope limited to the SWA
decode path: replace it with FlashInfer v0.6.17 non-tensor-core paged decode and
keep it only if the production service shows a stable net gain.

## Scope

1. Confirm the real Full/SWA decode split under the production CUDA graph with the
   existing ModelRunner and CUDA-event tooling. NCU application-replay time is not
   an acceptable performance baseline (T018 established that at 12B).
2. Compare Triton vs FlashInfer at the real SWA geometry (Q/KV heads 16/8, dim 256,
   FP8 E5M2, window 1024, page_size 1) for b8/b16/b32.
3. Wire it into the existing Triton backend's SWA decode dispatch mirroring the
   upstream FlashInfer backend's `fast_decode_plan`: one plan per step reused across
   the 40 SWA layers, no per-layer planning, no D2H sync, existing SWA pool and
   physical indices, no KV copy or expansion.
4. Keep Full decode, prefill, Humming, KV capacity and the three-tier cache
   unchanged; validate against the attention oracle, under the CUDA graph, at the
   window boundary and across slot reuse.
5. Measure real b32 decode and c8/c16/c32 service throughput; keep only on a stable
   net gain, otherwise close the candidate.

Out of scope: new kernels, other algorithms, pool resizing, precision changes.

## Result

Closed: neutral at best. Isolated kernel 1.92× at b8 but 1.02× at b32; in-model
40-layer SWA decode 11.49 → 9.93 ms (b8), 11.94 → 10.00 (b16), 12.29 → 12.07 (b32);
production c8 233.98 TPS vs 237.81 baseline (−1.6 %, inside the same ±2 % band the
unchanged TTFT shows). Code stays behind `SGLANG_GEMMA4_SWA_FLASHINFER_DECODE`
(default off). Full evidence, including the two graph-path defects found and fixed
during wiring and the explicit NOT COLLECTED list, is in
`runs/T018.1-SWA-DECODE.md`.
