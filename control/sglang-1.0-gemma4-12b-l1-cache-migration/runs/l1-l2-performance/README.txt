# M03 paired L1 vs L1+L2 performance

Status: paired performance cells complete and cleaned. Evidence: `paired-official-20261210T170000Z/run-output-retry1/`.

## Completed matched pair

The official one-batch run completed successfully in serial L1 then L1+L2 arms. Both captured the same 32 distinct 1,024-token token-ID prompts (fixture SHA-256 `573234fee9245c46bf0a6b7f5a9838acc79191f06069f4f08a59a5c64d237b3e`), produced one successful result each, and completed 4,096/4,096 output tokens with 0/32 early stops. Both realized Full=1,123,829 and SWA=40,960 device tokens and the frozen M02 compute settings; both had L3 absent. L1+L2 used the production auto-size guard: requested default ratio 2.0 resolved to 0.27497, allocating Full Host=309,024 and SWA Host=11,263 tokens (2.53+1.85 GB by the per-pool allocation logs); actual `/server_info` ratio is the resolved 0.27497, not the requested default. Duplicate reclaim was disabled in both arms, and the actual Rust extension identity is recorded in the L1+L2 directory.

| Metric | L1 | L1+L2 | L1+L2 minus L1 |
|---|---:|---:|---:|
| latency (s) | 13.2235 | 13.0005 | -0.2230 (-1.69%) |
| input throughput (tok/s) | 3,124.63 | 3,195.58 | +70.95 (+2.27%) |
| output throughput (tok/s) | 1,474.21 | 1,468.93 | -5.28 (-0.36%) |
| overall throughput (tok/s) | 2,787.76 | 2,835.57 | +47.81 (+1.72%) |
| last TTFT (s) | 10.4870 | 10.2542 | -0.2328 |
| last generation throughput (tok/s) | 1,497.84 | 1,502.08 | +4.24 |
| steady-state output throughput (tok/s) | 1,475.27 | 1,470.18 | -5.09 (-0.34%) |
| cache hit rate | 0.0002 | 0.0002 | 0 |

The difference is small and mixed: it does not establish a general L2 performance benefit. L2 recorded 11,170 Full and 11,170 SWA backup tokens (1,921,597,440 backup bytes) during this one-batch run; a nonzero backup count is not evidence of a Host hit or restored data. This is performance characterization of the specified workload only; the separate bounded pressure A/B remains the evidence for reclaim efficacy. Full pair evidence and a reproducible saved-artifact acceptance check are in `paired-official-20261210T170000Z/assessment.md` and `runs/validate-matched-l1-l2-performance.py`.

Use the official `sglang.benchmark.one_batch_server` workload also used for active-v1 T020: 32 parallel requests, 1,024 random input tokens, 128 output tokens, seed 42, decode graph full through batch 32. Preserve the same model, tokenizer, benchmark client, compute environment, and frozen M02 production settings in both arms. The treatment is enabling native L2 Host cache only. Do not carry over T020's 512-token chunk or its 65,536 Full pool; M03 uses chunked prefill=2,048, SWA=40,960, requested total tokens=1,146,880, and the established production memory fraction. M02 server_info records actual Full=1,123,829 and SWA=40,960 (requested total is not realized Full capacity). Require both arms to match those actual device capacities.

## Arms

- L1: no `--enable-hierarchical-cache`, no L3; normal device Radix only.
- L1+L2: `--enable-hierarchical-cache --hicache-write-policy write_through --hicache-io-backend kernel --hicache-mem-layout page_first --hicache-host-memory-mode cache`; omit `--hicache-ratio` so the production default request (2.0) remains subject to the v1 host-memory auto-sizing guard (default 0.8 fraction after the reserve). On this run the guard resolved it to 0.27497, allocating Full/SWA Host pools of 309,024/11,263 tokens. An explicit `--hicache-ratio 2` disables that guard and could request more pinned memory than this workstation's available host budget at production device capacity. No storage backend; assert `hicache_storage_backend=null`.
- Duplicate reclaim was disabled in both arms with `SGLANG_HICACHE_SKIP_HOST_DUPLICATE_RECLAIM=1`. This isolates baseline write-through HiCache rather than evaluating the optimization; the environment default also remains disabled pending PythonCore parity disposition.

## Fixed client and identical inputs

Run the official `one_batch_server` client with `--dataset-name random --dataset-path /data/sglang-hicache/datasets/ShareGPT_V3_unfiltered_cleaned_split.json` in addition to the 32/1,024/128 flags. This keeps the official ShareGPT-derived tokenized prompts deterministic and avoids network access; the runner wraps only the dataset-return point to capture actual token IDs.

The runner wraps the official client only to capture the actual token-ID fixture returned by its official seeded dataset path. Verify byte-identical fixture hashes across arms. Do not substitute a custom workload for the benchmark.

Run serially under `/tmp/f1-r16b-gpu-exclusive.lock`. Save client/server logs, fixture and hash, server_info, actual Full/SWA/Host capacities, effective auto-sized ratio, extension source/binary/Torch identity for L2, output JSONL, status and cleanup observations. Report latency, input/output and steady-state output throughput where available, cache-hit rate, requested/completed output tokens, early-stopped request count, and paired delta. `--disable-ignore-eos` permits prompt-dependent early EOS stops; record actual output-token and early-stop counts and require them to match across arms rather than requiring 4,096 tokens or zero stops. The official client validates each finish reason and rejects request errors/NaN. The single one-batch workload may or may not create L2 evictions or Host hits; interpret L2 traffic together with returned data and cache hits and must not be presented as evidence of cache benefit. Do not interpret the older T020 run (M02 chunk=512, Full=65,536, no M03 L2 pair) as an M03 comparison.
