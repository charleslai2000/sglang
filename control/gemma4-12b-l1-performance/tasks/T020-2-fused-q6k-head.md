# T020.2 — Fused Q6_K LM head

Status: COMPLETE · Base `2cd93e56b9` · Report `runs/T020.2-FUSED-Q6K-HEAD.md`
Cells: `/data/sglang-hicache/gemma4-12b/runs/t020/t0202-*`

## Objective

Replace the chunked "dequantise the head into bf16 scratch, then GEMM" pipeline with
a single fused dequant-GEMM for the fixed shape M=32 / N=262144 / K=3840, using the
TileLang Dequant GEMM architecture and llama.cpp's exact Q6_K decode: each CTA owns
consecutive vocabulary rows (BM=32, BN=64, BK=256, 4 warps), reads the raw 210-byte
blocks, unpacks them in shared memory, evaluates the two-level scale product in
fp32, rounds to bf16 where the existing path rounds, and accumulates in fp32 on
tensor cores — with no expanded weights in global memory, no requantisation, no int8
activations, no second resident copy. Target ≤3 ms at b32 with a clear net gain,
then integrate into the CUDA graph and A/B the standard c32 service, keeping the old
path as fallback.

## Result

- Kernel: **2.11 ms** vs **6.15 ms** for the chunked path at the fixed shape
  (2.9×, −66 %), 390 GB/s of packed weight read; dequant/MMA bound, not DRAM bound
  (0.83 GB read = 0.98 ms at the 841 GB/s roofline). Graph replay bit-identical.
- Accuracy vs fp32 oracle on the real head and real activations: fused 2.5e-3
  relative, deployed chunked 3.3e-3 — the fused path is the more accurate one; vs the
  deployed path itself 1.5e-3 at logits peak 2.28.
- Tile-shape sweep: the specified 32×64×256/128thr/1stage is also the fastest of five
  (2.33, 2.92, 2.89, 2.86 ms for the alternatives; BK=512 was numerically wrong and
  rejected).
- A/B, same code and resources, only `SGLANG_GGUF_FUSED_Q6K_HEAD` differs:
  b32 1K decode 1,180.1 → **1,369.7 tok/s (+16.1 %)** and 27.33 → 23.55 ms/step;
  c32 1024→256 all-hot 1,173.46 → **1,356.25 tok/s (+15.6 %)**, TPOT 25.69 → 21.81 ms;
  steady cached 1,001.24 → **1,183.29 tok/s (+18.2 %)**; steady rotate 819.20 → 910.22
  (+11.1 %). TTFT and cache hit rates unchanged.
- GPU time (nsys, steady window): head 19.3 % (6.34 ms/step) → 7.7 % + 0.3 % softcap
  (2.33 ms/step), i.e. 43.8 s → 17.9 s of the window; memory-controller utilisation
  84.1 % → 75.9 % at higher throughput, confirming the traffic cut.
- Fallback: `SGLANG_GGUF_FUSED_Q6K_HEAD=0` restores the old path exactly (verified by
  the off-arm of every pair); any runtime failure disables the fused path after one
  warning. 4 unit tests cover decode equality, fallback, eligibility gates and the
  padded short-batch path.

## Remaining

- The kernel is dequant/MMA bound at 390 GB/s of packed weights; a later pass could
  try vectorised 2/4-byte block loads or BK=128 for occupancy. Not needed for this
  Goal's target and not attempted.
- The first process after a TileLang cache miss pays a ~5 s JIT compile inside the
  first forward when the launcher skips warmup; kernels are cached under
  `SGLANG_CACHE_DIR/tilelang`, and a launcher that keeps its warmup request absorbs
  it at startup.
