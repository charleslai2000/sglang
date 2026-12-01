# T020.1 — L1 performance convergence

Status: COMPLETE (all five requirements addressed; report `runs/T020.1-CONVERGENCE.md`)
Base: `f01c293703` · Work area: `control/gemma4-12b-l1-performance/**`, cells under
`/data/sglang-hicache/gemma4-12b/runs/t020/`

## Objective

Converge the L1-only baseline: verify the official raw records, complete the
cold/all-hot c32 pairs on the E4B steady driver, audit the prefill logits path and
the 4,096-token chunk, decompose GPU time and utilisation before/after, and accept
with real b32 + c32 throughput including TTFT, TPOT, hit rate, GPU duty and memory
bandwidth utilisation. No L2/L3, no kernel changes, no reopened operator candidate.

## Result

- **Raw-record verification** (`verify_client_records.py`): 9/9 cells pass every
  identity check (throughput = generated/duration, hit = cached/prompt, cached =
  device+host with host = 0, prefill = prompt/ttft). Established that the official
  client's 30K number (790.57 tok/s) is a lower bound: trace 821.18, server
  steady 820.17, and the in-step bubble is ~0, so the gap is the response path.
- **E4B steady pairs** (`t007_steady_c32.py`, rotate + cached, 32 clients, 90 s):
  chunk 2,048 vs 4,096 with identical resources gives **819.20 vs 819.20** tok/s
  (rotate, hit 69.5 %) and **1,001.24 vs 1,001.24** (cached, hit 98.2 %); SM duty
  94.8–96.5 %, memory controller 74.4–85.0 %.
- **Official c32 chunk pair**: cold 1024→256 515.57 → 522.94 tok/s (**+1.4 %**),
  all-hot 1,182.91 → 1,173.83 (**−0.8 %**); TTFT 4,920/4,900 ms cold, 404/418 ms
  hot. Chunk is honoured (prefill batches 2,048 vs 4,096 observed) and is not a lever.
- **Capacity trade** FULL 131,072→81,920 / SWA 40,960→65,536: **neutral** (−0.05 %
  and +0.25 %) while max SWA usage drops 1.00→0.62, i.e. the pool was never the
  prefill limiter. Trade declined.
- **Prefill audit**: no full-sequence logits anywhere — prefill computes logits for
  the 1–3 requests completing in that chunk (softcap grid 768 = 3 rows; MMQ/MVQ
  paths), total prefill head cost 0.34 s of a 157 s cell (0.2 %). Prefill is
  arithmetic-bound: 327,680 prompt tokens in 59.7 s of Humming GEMM ≈ 90 % of the
  card's int8 peak. No code change made; full-logprob semantics untouched.
- **GPU-time decomposition**: cold c32 humming 55.0 %, prefill attention 13.4 %,
  SWA decode 12.6 %, LM head 10.4 %; all-hot c32 humming 40.5 %, LM head 24.2 %,
  SWA decode 23.0 %, duty 96.8 %.
- **Bandwidth**: device roofline 876.8 GB/s read / 841.2 GB/s copy. NCU counters on
  the head's dequant kernel: 25.81 MB read + **60.18 MB written** per 8,192-row
  chunk in 114.59 µs. LM head true traffic is **4.82 GB/step at 760 GB/s (90 % of
  roofline)** — T020's "131 GB/s, 5–6× headroom" counted only the packed weights
  and is corrected in the report.
- **Defect (documented, not fixed)**: sliding-pool over-subscription
  (32 × (1,024 window + 1,024 generation) = 65,536 against a 40,960 pool) retracts
  requests and then hits `cudaErrorIllegalAddress` in
  `process_batch_result_prefill`. Fix belongs to the admission/retraction core that
  T019.2 owns; the report states the sizing constraint instead.

## Remaining

- The fused K-quant LM-head GEMM (0.83 GB instead of 4.82 GB per step) is the only
  remaining large lever and is a kernel change, out of scope.
- Sliding-pool over-subscription: needs an owner decision (admission check vs
  retraction guard) before the pool may be sized below
  `clients × (window + tail)`.
