# Plan — Gemma4 12B L1-only compute performance

## Established

- Baseline for this goal: `70347b7922` (T019.3 closeout). T019 is paused; nothing in its frozen
  configuration is changed here.
- 12B text geometry (`/data/sglang-hicache/gemma4-12b/model/config.json`): 48 layers = **40 SWA**
  (`swa_head_dim` 256, `swa_num_key_value_heads` 8, `sliding_window` 1024) + **8 Full**
  (`head_dim` 512, `num_key_value_heads` 1); `attention_k_eq_v` true, so both families store **K
  only** — 8 Full layers × 512 × 2 B = **8,192 B/token**, 40 SWA layers × 256 × 8 × 2 B =
  **163,840 B/token** (20×). Vocab 262,144, tied Q6_K head.
- Consequence for b32: the Full pool must hold 32 × context, and the SWA pool must hold
  32 × (window + in-flight chunk) because out-of-window slots are freed on insert
  (`SGLANG_OPT_UNIFIED_CACHE_FREE_OUT_OF_WINDOW_SLOTS`, default on since T019.2 item 1). 32 × 30K
  Full = 960K tokens = 7.86 GB and 32 × 1,280 SWA = 40,960 tokens = 6.71 GB, so the pinned
  1,146,880-token Full pool cannot coexist with the 30K cell: capacity is reduced per cell, which
  this goal authorises.
- `bench_one_batch` (`sglang.benchmark.one_batch`) builds **one** Extend over the whole prompt: at
  b32 that is 256K–960K tokens of activations (gate_up output alone is 15.7 GB at 8K), so it can
  only serve the 1K cell. `bench_one_batch_server` (official, same package) drives a real server
  with `--batch-size 32 --parallel-batch`, so chunked prefill applies and the decode steps are the
  real captured graph. Both are used, and the substitution is documented rather than hidden.

## Frontier

1. ~~Prove the per-cell pool envelope and run the four b32 decode cells + two c32 serving cells~~
   DONE — all six cells clean (plus two shared-prompt sensitivity cells and two reproductions).
2. ~~Decompose the measured decode Forward by kernel class from the nsys trace of the real graph~~
   DONE — geometry-audited classes in `runs/T020-L1-PERFORMANCE.md` §3.
3. ~~Only then decide whether a measured defect justifies a code change~~ DONE — one proven defect
   (`bench_serving` GGUF host expansion) fixed with tests; no production compute-path defect was
   proven, so no compute change was made.

Next goal-level step once the host returns: fetch the V100 `E057`/`E061` sources for the TileLang
port decision. Measured headroom says the port should target bytes-per-step, not tensor cores.

## Blocking

- V100 `E057`/`E061` kernel sources: `gpushare-v100` refuses SSH (`Connection refused`), the local
  trees hold no `E057`/`E061` artefacts (only `E021`, `S004` under `sglang-V100/.pi/experiments`),
  and the memory store has no reference. This is an external-resource blocker for that one
  deliverable; everything else proceeds.

## Active tasks

- `tasks/T020-l1-performance.md` — ACTIVE.

## T020.1 frontier (2026-12-01)

1. ~~Raw-record verification~~ DONE — 9/9 identity checks, and the client-vs-server
   decode-rate gap at 30K explained (response path, not kernels).
2. ~~Cold/all-hot c32 pairs on the E4B driver~~ DONE — rotate 819.20 / cached
   1,001.24 tok/s, identical at chunk 2,048 and 4,096.
3. ~~Prefill logits audit + 4,096 chunk~~ DONE — pruning already correct (1–3 rows
   per prefill forward, 0.2 % of the cell); chunk is honoured and neutral.
4. ~~Capacity trade + utilisation~~ DONE — FULL→SWA neutral; SM duty 95–99 %,
   memory controller 74–85 %.
5. Next lever (not authorised here): fused K-quant LM-head GEMM, 4.82 → 0.83 GB
   per decode step. Sliding-pool over-subscription crash needs an owner decision.

## T020.2 frontier (2026-12-01)

1. ~~Fused Q6_K dequant-GEMM at M=32/N=262144/K=3840~~ DONE — 2.11 ms vs 6.15 ms
   (2.9×), accuracy at least as good as the path it replaces, graph replay
   bit-identical, old path retained as fallback.
2. ~~CUDA-graph integration + standard c32 A/B~~ DONE — b32 +16.1 %, c32 +15.6 %,
   steady cached +18.2 %, TTFT/hit unchanged; head GPU time 6.34 → 2.33 ms/step.
3. Next (not authorised here): vectorised block loads / BK=128 for the remaining
   dequant-bound headroom; that is the only large bucket still below the roofline.

## T020.3 frontier (2026-12-01)

1. ~~Humming TuningConfig sweep on the b32 decode shapes (stream-K, CTAs/SM, stages)~~
   DONE — disable-stream-K rejected (slower on all six shapes, tile count <= SM count
   at M=32), `num_ctas_per_sm=2` kept for the `16 < M <= 32` bucket only,
   `evict_weights_first` absent from humming 0.1.12.
2. ~~Service A/B~~ DONE — b32 +1.95 %, c32 +1.92 %, steady p50 -1.3 %; Humming per step
   14.030 -> 13.356 ms, all other classes unchanged.
3. **L1 performance is frozen here** (per the architect's instruction): b32 1K decode
   23.01 ms/step / 1,401.7 tok/s, c32 1024->256 1,384.05 tok/s. Remaining wins need a
   new kernel (M=32-specialised tile, fused projections) or fewer KV bytes per step —
   not configuration, and not authorised under the L1 line.
