# T017 — Humming W4A16 acceleration for the 12B Q4_0 GGUF

Baseline `b4150f8ce4` (T016 acceptance). Goal: replace the Q4_0 GEMM that took
87.0 % of GPU time with Humming W4A16, without changing the weights, the pools or
the attention path, and then root-cause the L3 restore failure at the target SWA
capacity.

## Scope

1. Convert Q4_0 → Humming (`uint4`, group 32, fp16 scale, implicit zero point 8)
   inside `GGUFLinearMethod.process_weights_after_loading`, after the shard
   materialisation; keep the native GGUF path as the fallback and behind a switch.
2. Verify: every converted weight, full-model logits, long-sequence output, graph
   replay. A single matching BOS token does not count as correctness.
3. Accept on c1/c8/c16/c32 at Full 1,146,880 / SWA 40,960, chunked prefill 2048.
4. Then locate the L3 restore failure branch and its capacity ledger: requested /
   available / evictable / pinned / recovery window / allocation-failure reason.
   Enlarging the SWA pool to bypass is forbidden.

## Result

Kernel: `mul_mat_q4_0` 87.0 % of GPU time → Humming W4A16 for all 192 Q4_0 linears
(48 layers × 4), weights bit-exact (10.9e9 values, 340.6e6 scales unchanged).

Throughput at the target pools (frozen `bench_multiturn.py`, 1024/256):

| cell | before (native) | after (Humming) | speed-up |
|---|---|---|---|
| c1 | 36.28 | 64.52 | 1.78× |
| c8 | 58.14 | 237.81 | 4.09× |
| c16 | 60.37 | 171.58 | 2.84× |
| c32 (4 rounds) | 51.30 | 222.28 | 4.33× |
| three-tier c8 | 61.94 | 246.49 | 3.98× |
| long c8 (5000-in) | 17.04 | 88.81 | 5.21× |

Zero failed requests in every cell; cache-hit rates identical cell-for-cell.

Correctness: conversion weight-exact; per-operator error against an fp32 oracle is
3.7e-3 for Humming vs 1.6e-2 for the native kernel (the native MMQ accumulates each
32-value block in fp16). Full-model A/B therefore shows 94 % argmax agreement and a
long-prompt divergence — reported, not smoothed over. No fp16-accumulation mode is
available to close it (`SGLANG_HUMMING_USE_F16_ACCUM=1` asserts on bf16 activations).

Capacity: the transformed layout costs +0.46 GB resident, so the Full pool resolves
to 1,088,671 (SWA 40,993 fixed) instead of 1,131,679 — reported; §7/§8 of the report
lists the options and none was applied silently.

L3 restore: root cause located in `UnifiedRadixCache._execute_kv_backup` — host
backup dropped for lack of host slots while the device pools still had thousands of
evictable tokens; the node never becomes durable, so the cold start judges
`no_material` and recomputes. Exact numbers and the second finding (the extent
backend's metadata manifest is not persisted on the harness's SIGTERM shutdown) are
in the report §6.

## Remaining

- Decide the +0.46 GB trade (§8): accept, adjust `--mem-fraction-static`, or pack the
  group scale as fp16 and re-qualify.
- L3: make the host-backup path able to reclaim pinned host slots, or make the extent
  metadata durable across an abrupt stop; then restore at the production pools.
- Optional: native-vs-Humming comparison against llama.cpp for the output drift, and
  c32 at the frozen 20 rounds.

## Links

Report: `control/gemma4-12b-qat-gguf-compact/runs/T017-HUMMING-ACCELERATION.md`.
