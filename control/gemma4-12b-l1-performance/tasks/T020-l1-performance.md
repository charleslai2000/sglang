# T020 — 12B L1-only compute performance

Status: COMPLETE (matrix measured and reported; V100 handover blocked)
Work area: `control/gemma4-12b-l1-performance/**`, GPU cells under `/data/sglang-hicache/gemma4-12b/runs/t020/`

## Objective

Give the architect a defensible L1-only performance baseline for the 12B deployment: real b32
decode at 1K/8K/16K/30K, c32 service at 64→256 and 1024→256 with a warm cache, and a per-kernel
decomposition of the measured decode step in native CUDA-graph time.

## Inputs

- Baseline `70347b7922`; checkpoint
  `/data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf`
  (sha256 `93567e57…a538b`).
- Official clients: `python -m sglang.benchmark.one_batch_server` (batch cells — the in-process
  `one_batch` cannot chunk a 32×8K extend) and `python -m sglang.benchmark.serving` (service cells).
- Accepted compute switches: `SGLANG_GGUF_HUMMING=1` (default), `SGLANG_FA2_RAGGED_EXTEND=1` with
  `SGLANG_T011_BF16_PREFIX_BUDGET_MB=128`, chunked tied LM head (default for head rows ≥ 131,072).
- Telemetry: nsys 2025.1.3 session window over the real service (`nsys launch --session-new`).

## Completion

Report with, per cell: exact argv, the pools actually resolved, official throughput/latency, and
the kernel-class time shares of the decode step; defect list with before/after measurement for
anything changed; explicit disposition of the V100 `E057`/`E061` source handoff.

## Result

Report: `runs/T020-L1-PERFORMANCE.md`. Every cell L1-only, official clients, one session each.

- Decode b32 (`one_batch_server`, 128 out, distinct contexts): 1K 27.20 ms/step / 1,186 tok/s,
  8K 30.64 / 1,053, 16K 34.30 / 940, 30K 40.80 / 791. Shared-prompt sensitivity: 1K 24.80 / 1,301
  (+9.7 %), 30K 35.96 / 897 (+13.5 %) — same pages hit in L2.
- Service c32 (`serving`, 320 requests, `request-rate inf`, 256 out, 100.0 % device cache hit and
  0 % host in both cells): 64→256 1,432 tok/s (TPOT 20.93 ms), 1024→256 1,183 tok/s
  (TPOT 25.52 ms).
- Decomposition in native graph time, geometry-audited (40 SWA + 8 Full attention launches per
  step, launch ratio exactly 5.0): Humming 10.4 ms flat, LM head 6.3 ms flat, SWA attention
  7.6 ms flat, Full attention 0.60→3.55→6.90→12.44 ms for 1K→8K→16K→30K, rest ≤1.9 ms. At 30K
  attention is 51 % and the GEMM family 27 %.
- Defect fixed: `bench_serving --model <file>.gguf` made the client expand the whole checkpoint on
  the host (~1 GB/s to 19.9 GB, OOM at 64 requests before the first send); `.gguf` is now short-
  circuited in `check_chat_template`, with 4 unit tests. After the fix the same command completes
  320 requests.

## Remaining

- V100 `E057`/`E061` source handover: host refuses connections on 53003 and 22 (verified), no local
  copy anywhere. Retrieve via `ssh gpushare-v100 'ls -d /root/e001/*E057* /root/e001/*E061*'` when
  the host returns.
- Not pursued by design: eviction/Extent/WAL/persistence (T019 line, paused) and any kernel or
  algorithm change (attention and GEMM buckets are already 590–710 GB/s; the remaining headroom is
  bytes, not FLOPs).
