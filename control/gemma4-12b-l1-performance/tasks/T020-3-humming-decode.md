# T020.3 — Humming SM86 decode tuning

Status: COMPLETE · Base `bfaf19ee72` · Report `runs/T020.3-HUMMING-DECODE.md`

## Objective

One bounded pass over Humming's own tuning knobs for the GEMM shapes the b32
decode step actually uses, challenging 1,500 TPS at b32 1K decode (23.55 ms → ~21.3 ms
per step). Only three mechanisms, chosen from upstream PR #130 and Humming's
TuningConfig interface:

1. disable stream-K when the output tile count already fills the GPU,
2. 2 CTAs/SM with the heuristic pipeline stages (and with 2/3 stages),
3. `evict_weights_first` when `grid_m == 1`.

No new kernels, no full parameter search. Keep the configuration only with a
stable net gain, verified on b32 decode and the standard c32 service, with
numerics, weight format and KV capacity unchanged.

## Interface recon (installed humming 0.1.12, `g636ba8564`)

* `TuningConfig` exposes `block_shape`, `warp_shape`, `use_stream_k`,
  `num_stages`, `num_ctas_per_sm`, `raster_group_m`, `num_write_splits`,
  `multi_cast_size_{a,b}`, `reduce_overlap_last_stage_only`, `use_tma*`.
* `humming_forward(..., tuning_config=<json>)` accepts either a single config dict
  or the heuristic list form `[[m_lo, m_hi, config], ...]`, so a per-batch-bucket
  override is possible without touching other buckets.
* **`evict_weights_first` does not exist in this version** — no field in
  `TuningConfig`, no L2/cache-hint plumbing in `csrc/launcher/*`. Mechanism 3 is
  therefore unavailable, not merely untested (evidence: `grep -rn evict humming/`).
* `raster_group_m` (the other half of #130) is already applied by
  `humming.tune._apply_raster_group_m` and is a no-op at decode, where `grid_m`
  is 1.

## Shapes measured (from the nsys trace of the real b32 step)

| N | K | calls/step | share of Humming | heuristic (M=32) |
|---|---|---|---|---|
| 30720 | 3840 | 48 | 46.3 % | block 32×256×64, stream-K, 1 CTA/SM, 3 stages |
| 3840 | 15360 | 48 | 28.0 % | block 32×64×128, stream-K, 1 CTA/SM, 3 stages |
| 8192 | 3840 | 40 | 12.7 % | block 32×128×64, stream-K, 1 CTA/SM, 3 stages |
| 3840 | 4096 | 40 | 7.6 % | block 32×64×128, stream-K, 1 CTA/SM, 3 stages |
| 9216 | 3840 | 8 | 2.8 % | block 32×128×64, stream-K, 1 CTA/SM, 3 stages |
| 3840 | 8192 | 8 | 2.6 % | block 32×64×128, stream-K, 1 CTA/SM, 3 stages |

Every shape lands on 1 CTA/SM: the heuristic's own `num_ctas_per_sm=2` base is
reduced by the `num_blocks_n * num_blocks_m * 2 < num_sms * num_ctas_per_sm` loop,
so at M=32 the 120-tile gate_up runs 120 CTAs on 82 SMs (1.46 waves) and the
15-tile down_proj runs 82 stream-K CTAs.

Measurement note: a plain launch loop measures Humming's Python dispatch
(~100 µs/call), which is larger than most of these kernels, so all numbers below
are CUDA-graph replays of 16 back-to-back calls — the same execution mode the
decode path uses.

## Result

* **Mechanism 1 (disable stream-K at large output tiles) rejected**: slower on all six
  shapes by 5-16 %. At M=32 the output tile count is 15-120, at or below the 82 SMs, so
  the split-K *is* the parallelism.
* **Mechanism 2 kept, one field only**: `num_ctas_per_sm=2` in the heuristic's bucket
  for `16 < M <= 32`, everything else as the heuristic chose. gate_up 105.8 -> 102.6 us
  (+3.6 %), down_proj 65.7 -> 61.8 (+6.3 %), qkv 33.1 -> 31.0 (+6.7 %), o_proj neutral.
  Extra pipeline stages are noise once CTAs/SM is 2.
* **Mechanism 3 unavailable**: humming 0.1.12 has no `evict_weights_first` and no L2
  cache-hint plumbing in the launcher. Reported, not tested.
* Service A/B: b32 1K 1,374.8 -> 1,401.7 tok/s (+1.95 %), c32 1024->256 1,357.92 ->
  1,384.05 (+1.92 %), steady cached p50 6.600 -> 6.516 s, rotate 8.47 -> 8.36 s. Traced
  Humming per step 14.030 -> 13.356 ms; every other class unchanged.
* Numerics: <=2 bf16 ULP (output rounding of a different CTA split), weights, weight
  format, KV capacity and the number of compiled kernels unchanged. Guarded by
  Humming's own `max_smem_size` ceiling; env default `cta2`, `""` disables.
* **1,500 TPS not reached** and not reachable by configuration: the whole measured
  config space is worth ~0.55 ms/step against the 2.2 ms the target needs. The L1 line
  is frozen at b32 1K 23.01 ms/step (1,401.7 tok/s), Humming 13.36 ms, SWA decode
  7.72 ms, fused head 2.27 ms.
