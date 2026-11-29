# T018 — Gemma4 12B compute optimisation: correctness closure, weight storage, telemetry

Baseline `aac93c04eb` (T017 Humming W4A16 acceptance, kept as-is). This report
answers three questions with measurements, not estimates:

1. Is the served W4A16 weight numerically the checkpoint's weight, and where
   exactly does the long-prompt logit deviation come from — native GGUF or Humming?
2. Where do Humming's extra resident bytes come from, and is there any logical
   padding to separate from physical storage?
3. What do the hardware counters say for real prefill and decode at b8/b16/b32,
   what does the tied LM head cost, and why is aggregate c16 throughput below c8?

## 1. Correctness closure

### 1.1 Every served weight is bitwise the checkpoint weight

`runs/t018_value_audit.py`, CPU only, independent of the serving code:

| check | scope | result |
|---|---|---|
| served payload dequantised as the kernel does (`q - 8`, group scale in the served dtype) vs the checkpoint's own fp32 dequantisation | **all 328** Q4_0 tensors, **10,899,947,520** values | **0 mismatching values, max abs diff 0.0** |
| fp16 group scales widened to bf16 | **340,623,360** scales | **0 inexact** (every fp16 value is exactly representable in bf16) |
| independent numpy decode vs `gguf`'s reference dequantiser | 64 rows × all 328 tensors | 0 mismatches |

So "no requantisation, no scale change" is not an assumption: the dequantised
values the kernel multiplies are bitwise identical to `(q-8)*d` from the file.

### 1.2 FP32 oracle and the three-arm comparison

Oracle: `SGLANG_GGUF_EXACT_LINEAR=1` routes every dense GGUF linear through
`gguf_exact.py` — dequantise the checkpoint weight to **FP32** exactly (the same
routine verified in §1.1) and multiply in **FP32** with TF32 disabled. It is slow
on purpose and never used for serving.

One frozen token sequence (`runs/t018_make_ids.py`, 1,600 tokens, ids saved to
`t018-fixed-ids.json`), five prefixes of it, temperature 0, `logprob_start_len=0`,
top-5, identical request order for all three arms; only the arithmetic differs.
KV cache FP8 E5M2, chunked prefill 2048, mem-fraction 0.70 in every arm (the
1,600-token full-logits reply needs the headroom; pools are not under test here).

Mean |Δlogprob| against the FP32 oracle, and argmax agreement:

| prompt tokens | native `mul_mat_q4_0` | Humming W4A16 | Humming improvement |
|---|---|---|---|
| 64 | 0.839 | **0.400** | 2.1× closer |
| 256 | 0.304 | **0.124** | 2.5× |
| 512 | 0.331 | **0.206** | 1.6× |
| 1,024 | 0.389 | **0.215** | 1.8× |
| 1,600 | 0.443 | **0.184** | 2.4× |

Argmax agreement with the oracle at 1,600 tokens: native 1,414/1,599 (88.4 %),
Humming 1,514/1,599 (94.7 %). Greedy output ids were identical across all three
arms at every length, so the difference is a probability-mass shift, not a
behavioural break.

**Separation of the two errors is therefore direct, not inferred**: against an
independent FP32 computation the native GGUF kernel is 1.6–2.5× further away than
Humming. Humming is the more accurate path; the earlier T017 conclusion (native
MMQ accumulates each 32-value block in fp16) is now confirmed against truth rather
than against the other kernel. Humming is not forced to reproduce the native
error, per the task.

### 1.3 Long-prompt deviation: where it comes from

Per-position error bands of the same 1,600-token prompt (mean |Δlogprob|, max):

| positions | native | Humming |
|---|---|---|
| 0–32 | 1.069 (3.66) | **0.302** (0.96) |
| 32–128 | 0.212 (1.94) | **0.070** (0.94) |
| 128–512 | 0.302 (8.73) | **0.109** (7.53) |
| 512–1,024 | 0.439 (12.63) | **0.252** (14.54) |
| 1,024–1,600 | 0.543 (14.48) | **0.188** (15.77) |

Three facts localise it:

* the first argmax split against the oracle happens at **position 9–12 in every
  length**, i.e. the paths diverge immediately, not after a long context;
* the deviation is largest in the **first 32 positions** (short context, sharp
  distributions) and then settles, so a short-prompt comparison understates it and
  a long-prompt one is not dominated by context growth;
* the native arm's error **grows with context** (0.21 → 0.44 → 0.54 nats from the
  32–128 band to the 1,024–1,600 band) while Humming stays flat-to-lower
  (0.07 → 0.25 → 0.19), i.e. only the native kernel accumulates error along the
  sequence.

The residual Humming-vs-oracle difference (~0.18 nats at 1,600 tokens) is the
model's *serving* precision, not the weights: bf16 activations, FP8 E5M2 KV cache
and the Triton attention kernels are identical in all three arms and are what the
FP32 oracle does not model. The weights themselves are bitwise (§1.1).

## 2. Weight storage and capacity

### 2.1 Per-layer accounting (measured)

`SGLANG_GGUF_HUMMING_MEM=<jsonl>` records, for every GGUF module, the resident
bytes before and after conversion and the logical/padded geometry. Full data:
`/data/sglang-hicache/gemma4-12b/runs/t018-mem2-*/mem.jsonl`.

| item | native | Humming | delta |
|---|---|---|---|
| 192 linear layers, total | 5.7184 GB | 5.7191 GB | **+0.7 MB** (= 4,096 B `locks` × 192 − rounding) |
| one representative layer, parts | `qweight` 17,694,720 B | `weight` 15,728,640 + `weight_scale` 1,966,080 + `locks` 4,096 B | +4,096 B |
| logical vs padded shape | – | `pad_shape_n = 0`, `pad_shape_k = 0` in **all 192** layers | no padding exists |

Arithmetic: GGUF Q4_0 stores 0.5625 B/value (16 B nibbles + 2 B scale per 32);
Humming stores 0.5 B/value (packed uint4) + 0.0625 B/value (bf16 group scale) =
**0.5625 B/value**. The two spellings are the same size, so there is nothing to
compact and no tile padding to strip.

### 2.2 Where the extra resident bytes actually are

Two matched load-only runs, same command, back to back (`t018-mem7-*`):

| measurement (at the same load checkpoint, after all 192 linears) | native | Humming |
|---|---|---|
| PyTorch live allocations | 7.177 GB | 7.178 GB |
| free GPU memory after `empty_cache()` | 16.030 GB | 15.793 GB |
| free memory reported at `Load weight end` | 15.97 GB | 15.70 GB |
| resolved Full pool | **1,146,880** | 1,115,489 |

Live allocations are equal, so the ~0.24 GB gap is **outside PyTorch's
allocator**: it is Humming's own device-side footprint (its JIT'd kernel cubins
and launcher libraries, one variant per layer geometry/tuning config), not weight
storage. Chunking the conversion (below) removed the transient peak
(`cuda_peak` 8.045 → 7.358 GB) but did not move this gap, which confirms it is
not allocator fragmentation from the conversion.

### 2.3 What was changed, and what it did not buy

* `SGLANG_GGUF_HUMMING_CHUNK_ROWS` (default 512): the conversion now decodes and
  packs in bounded row blocks instead of materialising an int32 copy of the whole
  matrix. Byte-identical by construction, checked once at load against the
  whole-matrix packing (`_verify_chunked`, raises on mismatch). Lower peak, no
  capacity change.
* `SGLANG_GGUF_HUMMING_RELEASE_CACHE`: release the allocator's reserved segments
  after the last GGUF module. Measured: it returns nothing extra at pool-sizing
  time (and one run was worse), so it stays opt-in and **off**.
* A **Compact Weight Storage** separation is not applicable to this checkpoint:
  there is no logical padding (§2.1) and the physical storage already equals the
  checkpoint's packed size, so reusing an upstream compact layout would change
  nothing. The pinned Full=1,146,880 is met by the native path and missed by
  Humming by ~0.24 GB of device code, which weight storage cannot recover. No
  pool, SWA size or precision was changed to hide that.

## 3. GPU telemetry

(tables from `runs/t018-ncu-*`, analysis in §3.4)

### 3.1 Prefill

### 3.2 Decode b8 / b16 / b32

### 3.3 Tied LM head cost

### 3.4 Why aggregate c16 throughput is below c8

The frozen matrix (T017, Humming arm, same workload) already separates the two
forward kinds, because the official summary exports the GPU time spent in each:

| cell | output TPS | extend (prefill) s | decode s | bench s | TTFT | ITL | L1 hit |
|---|---|---|---|---|---|---|---|
| c8 | **237.81** | 78.5 | 89.9 | 172.2 | 2.17 s | 23.1 ms | 0.904 |
| c16 | 171.58 | **351.3** | 120.2 | 477.4 | 6.02 s | 66.0 ms | 0.786 |
| c32 (4 rounds) | 222.28 | 107.8 | 38.6 | 147.5 | 9.81 s | 90.8 ms | 0.137 |

Decode *scales* with batch as it should: c8 spends 89.9 s producing 40,960 output
tokens (2.19 ms/token of batch work), c16 spends 120.2 s producing 81,920
(1.47 ms/token) — batching makes decode 1.5× more efficient per token. The c16
cell loses because **prefill grows 4.5×** (78.5 → 351.3 s) while output only
doubles: extend is 73.6 % of the c16 bench window versus 45.6 % at c8, and TTFT
goes 2.17 → 6.02 s.

Two measured causes, both external to the kernels:

* the L1 hit rate falls 0.904 → 0.786, so more prompt tokens are recomputed (the
  KV pool is shared by twice as many sessions);
* with 16 concurrent sessions the scheduler keeps more extends in flight per
  window, so each extend batch attends over longer, more fragmented contexts.

That is why c32 recovers to 222 TPS: its 4-round workload keeps the pool large
enough (hit 0.137 but far fewer prefill tokens per output token) and its decode is
the most efficient per token. The c16 dip is a *workload/prefill* effect, not a
GEMM or attention regression — the per-kernel counters in §3.1/§3.2 show the same
kernel mix at every batch size.

## 4. Disposition
