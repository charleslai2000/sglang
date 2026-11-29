# T018 — Gemma4 12B compute optimisation

Baseline `aac93c04eb` (T017 Humming W4A16 accepted and kept). Three work items,
each finished with measurements: correctness closure against an independent FP32
oracle, weight-storage accounting with the pinned capacity as the target, and
hardware telemetry for prefill plus decode b8/b16/b32.

## Scope

1. Fixed token sequence, FP32 dequantisation oracle, reference forward; localise
   the long-prompt logit deviation and separate native-GGUF error from Humming
   error. Verify all fp16 scales numerically. Do not force the native kernel's
   low-precision accumulation to be reproduced.
2. Account for Humming's extra resident bytes layer by layer; study upstream
   compact weight storage; separate logical tile padding from physical storage;
   restore Full=1,146,880 / SWA=40,960 by reusing upstream work. No requantisation,
   no precision loss.
3. Reuse the T014 CUPTI/NCU tooling: real prefill and decode b8/b16/b32 tensor
   core / SM / DRAM / occupancy / stall counters and the main kernel time shares;
   the tied LM head's real cost; why aggregate c16 throughput is below c8.

Not touched: the three-tier cache, the SWA pool size, any tuning knob.

## Result

* **Weights are bitwise**: all 328 Q4_0 tensors (10,899,947,520 values) dequantise
  through the served payload to exactly `(q-8)*d`, and all 340,623,360 fp16 group
  scales are bf16-exact. Cross-checked against `gguf`'s own dequantiser.
* **Three-arm comparison on one frozen 1,600-token sequence**: against the FP32
  oracle, mean |Δlogprob| is 0.443 (native `mul_mat_q4_0`) vs 0.184 (Humming) at
  1,600 tokens, argmax 88.4 % vs 94.7 % — Humming is the more accurate path, and
  the deviation is local (first argmax split at position 9–12 in every length),
  largest in the first 32 positions, and only the native kernel grows with context.
* **Memory**: the conversion is memory-neutral — 192 layers change by +4,096 B each
  (`locks`), zero tile padding anywhere, and 0.5625 B/value in both spellings. The
  residual ~0.24 GB is outside the PyTorch allocator (Humming's device code), so
  compacting weight storage cannot recover it; the native path still reaches the
  pinned 1,146,880 and the Humming path resolves 1,115,489–1,128,289 depending on
  the run. Reported, not hidden, and no pool/SWA/precision was changed.
* **Telemetry, LM head and the c16 dip**: see the report.

## Remaining

* Reduce Humming's device-code footprint (fewer compiled kernel variants) if the
  pinned Full pool is required *with* Humming — the only remaining lever that does
  not touch capacity, precision or the cache.
* Optional: rerun the oracle comparison with BF16 KV to separate FP8-KV error from
  activation-rounding error.

## Links

Report: `control/gemma4-12b-qat-gguf-compact/runs/T018-COMPUTE-OPTIMIZATION.md`.
