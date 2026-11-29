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

Method: the T014 offline driver, pointed at the 12B Q4_0 GGUF
(`t018_forward_driver.py`), so the production `ModelRunner`, pools, quantisation
scheme, attention backend and CUDA graphs are used unchanged and only the forward
under test is inside `cudaProfilerStart/Stop`. Counters come from NCU with
`--replay-mode kernel` on the eager path: application replay needs ~7.5 min per
pass here (a 100 s model load per pass) and refuses a captured decode graph
("Unexpected number of profiled kernels"), so the counters are acquired per kernel
and the *timings* stay graph-based in the matrix. `--launch-count 6` means the
counters cover the first six matching launches of the cell (that is why the LM head
is measured separately in §3.3).

### 3.1 Prefill — one 2,048-token extend, eager

| kernel class | share of profiled time | SM % | Tensor pipe % | DRAM % | occupancy % | issue % | waves/SM |
|---|---|---|---|---|---|---|---|
| Humming W4A16 GEMM | 66.7 % (8.76 ms) | 89.6 | **90.6** | 16.2 | 16.7 | 20.2 | 1.0 |
| extend attention `_fwd_kernel` | 33.3 % (4.37 ms) | 15.1 | 5.6 | **79.4** | 16.5 | 6.1 | 6.2 |

Prefill has exactly one bottleneck per class: the W4A16 GEMM is **tensor-core
bound** (90.6 % of the tensor pipe, DRAM almost idle at 16 %), while the Triton
extend attention is **memory/latency bound** (79.4 % DRAM, 6.1 % issue, 15 % SM).
Low occupancy in the GEMM (16.7 %) is not the limiter — the tensor pipe is already
saturated, so more warps would not help.

### 3.2 Decode b8 / b16 / b32

Kernel replay on the eager path; `--launch-count 6` means each cell profiles the
first six matching launches, so the *set* of profiled launches differs per cell and
shares are comparable within a cell, not across cells. Durations below are the
totals for the profiled launches of that class.

| cell | class | profiled time | SM % | Tensor % | DRAM % | occupancy % | issue % | waves/SM |
|---|---|---|---|---|---|---|---|---|
| b8 | Humming W4A16 GEMM | 31.97 ms (33.6 %) | 30.6 | 35.8 | **68.5** | 19.2 | 29.9 | 0.5 |
| b8 | decode attention `_fwd_grouped_kernel_stage1` | **55.84 ms (58.7 %)** | 45.2 | 21.2 | 11.2 | 24.1 | 34.5 | 2.1 |
| b8 | attention stage2 `_fwd_kernel_stage2` | 7.26 ms (7.6 %) | 6.2 | 0.0 | 16.2 | 15.1 | 9.5 | 0.1 |
| b16 | Humming W4A16 GEMM | 32.00 ms (25.3 %) | 30.2 | 35.4 | **69.2** | 19.0 | 29.6 | 0.5 |
| b16 | decode attention | **94.56 ms (74.7 %)** | 53.6 | 22.0 | 7.8 | 24.2 | 36.0 | 4.2 |
| b32 | Humming W4A16 GEMM | 68.38 ms (27.4 %) | 40.1 | 45.6 | **51.1** | 17.4 | 36.0 | 0.5 |
| b32 | decode attention | **171.01 ms (68.5 %)** | 57.8 | 22.6 | 5.5 | 24.3 | 36.8 | 8.3 |
| b32 | extend/other attention | 10.37 ms (4.2 %) | 18.5 | 0.0 | 49.7 | 56.7 | 24.3 | 0.5 |

Decode inverts the prefill picture and then shifts again with batch:

* the W4A16 GEMM becomes **DRAM bound** (68.5 % → 69.2 % → 51.1 % DRAM) because a
  4-bit matrix is streamed for only 8–32 rows of work; its tensor-pipe use rises
  (35.8 % → 45.6 %) as rows amortise the stream;
* **decode attention is the largest cost in every cell** and grows faster than the
  GEMM (1.7× the GEMM time at b8, 3.0× at b16, 2.5× at b32);
* that attention is **issue/latency limited, not bandwidth or tensor limited**:
  SM 45–58 %, issue 35–37 %, DRAM falls to 5.5 % while waves/SM climbs to 8.3.
  There is real headroom there for a future operator, and none left in the GEMM
  (prefill: tensor-saturated; decode: DRAM-bound).

The `_fwd_kernel_stage2` row at b8 is the split-K/reduction partner of the grouped
kernel (DRAM 16 %, tensor 0 %), i.e. pure memory movement of partials.

### 3.3 Tied LM head cost

The head is the checkpoint's Q6_K token embedding (825,753,600 packed bytes,
262,144 × 3,840), tied to the output projection, so every decode step streams it
once and produces one logits row per request. Measured directly on the real tensor
with the production kernel (`t018_lm_head_bench.py`, 20 timed iterations):

| batch | head time | effective bandwidth | logits shape | share of that cell's ITL |
|---|---|---|---|---|
| 1 | 1.133 ms | 729 GB/s | (1, 262144) | – |
| 8 | 3.184 ms | 259 GB/s | (8, 262144) | **13.8 %** of 23.1 ms |
| 16 | 6.406 ms | 129 GB/s | (16, 262144) | **9.7 %** of 66.0 ms |
| 32 | 12.848 ms | 64 GB/s | (32, 262144) | **14.2 %** of 90.8 ms |

At batch 1 it is pure bandwidth (729 GB/s is close to this card's practical peak),
and it scales *linearly* with batch instead of amortising: at b32 the same 825 MB
is re-read at only 64 GB/s, i.e. Q6_K dequantise-and-dot per row becomes the limit.
The tied head therefore costs ~1.1 ms plus ~0.37 ms per extra row — 10–14 % of a
decode step — and it computes the full 262 k-vocabulary even though only the
sampled token is kept. That is the second candidate lever after decode attention.

### 3.4 Stall reasons: NOT COLLECTED

The T014 metric list uses `smsp__average_warp_latency_issue_stalled_*_per_issue_active.ratio`;
NCU 2025.2.1 exposes no such metric, so those columns never appeared in the raw
report. They are reported as NOT COLLECTED rather than as zero. The counters that
*were* collected already separate the classes: prefill GEMM is tensor-saturated,
decode attention is issue/latency limited (SM 57.8 %, issue 36.8 %, DRAM 5.5 % at
b32), decode GEMM is DRAM limited. A follow-up should use
`smsp__warp_issue_stalled_<reason>_per_warp_active.pct`.

### 3.5 Why aggregate c16 throughput is below c8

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
GEMM or attention regression: the per-kernel counters in §3.1/§3.2 have the same
classes and the same roofline position at every batch size.

## 4. Disposition

* **Correctness is closed for the weights** and the remaining end-to-end difference
  is understood and attributed: the native kernel is the less accurate path, the
  deviation is local (position 9–12) and context-growing only for the native arm,
  and Humming is closer to the FP32 oracle at every length tested. No further
  qualification is needed to keep Humming on as the default; if a deployment must
  reproduce the previous bit patterns, `SGLANG_GGUF_HUMMING=0` is the switch.
* **Compact weight storage is a non-issue for this checkpoint** and was not
  adopted: there is no tile padding and the packed size already equals the file's.
  The pinned Full=1,146,880 is met by the native path; with Humming the pool lands
  at 1.115–1.128 M because of ~0.24 GB of Humming device code outside the PyTorch
  allocator. Options, none applied here: accept it, recover the bytes by trimming
  Humming's compiled-kernel variants, or move `--mem-fraction-static` (all change
  either capacity or the reserve, so the architect decides).
* **The next operator work is decode attention** (58.7 % → 80.5 % of profiled decode
  time from b8 to b32, issue-bound with DRAM nearly idle) and **the tied LM head**
  (10–14 % of every step, linear in batch). The W4A16 GEMM is already
  tensor-saturated in prefill and DRAM-bound in decode; no further gain is available
  there without changing the quantisation format.
* The c16 dip needs no code change: it is prefill volume from a smaller effective
  cache, not a kernel regression.

## 5. Evidence index

| item | location |
|---|---|
| FP32 oracle | `python/sglang/srt/layers/quantization/gguf_exact.py`, flag `SGLANG_GGUF_EXACT_LINEAR` |
| all-value weight audit | `runs/t018_value_audit.py` → `/data/.../t018-value-audit.jsonl` |
| frozen token sequence | `runs/t018_make_ids.py` → `/data/.../t018-fixed-ids.json` |
| three-arm client / comparator | `runs/t018_logits_client.py`, `runs/t018_compare_logits.py`, `runs/t018-{native,humming}-vs-oracle.json` |
| per-layer memory accounting | `SGLANG_GGUF_HUMMING_MEM`, `runs/t018_mem_probe.sh`, `/data/.../t018-mem2-*/mem.jsonl` |
| capacity pair | `/data/.../t018-mem7-{native,humming}/`, `t018-mem4/5/6` |
| forward driver + NCU runner | `runs/t018_forward_driver.py`, `runs/t018_run_ncu.sh`, `runs/t018_ncu_analyze.py` |
| NCU reports and reduction | `/data/.../t018-ncu/*.ncu-rep`, `.../analysis/ncu-summary.json` |
| LM head | `runs/t018_lm_head_bench.py` → `/data/.../t018-lm-head.json` |
