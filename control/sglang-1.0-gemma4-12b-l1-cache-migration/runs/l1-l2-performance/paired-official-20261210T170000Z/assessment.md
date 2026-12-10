# M03 official matched L1 / L1+L2 performance pair

Status: PASS for the bounded paired workload; no general L2 performance-benefit claim.

## Protocol and acceptance

The official `sglang.benchmark.one_batch_server` client ran serially under the designated GPU lock with the frozen M02 model, tokenizer and compute environment. The workload was 32 parallel seeded random prompts, each 1,024 token IDs, max output 128, seed 42. L1 had no HiCache; L1+L2 enabled native Rust `UnifiedRadixCache` + `RustUnifiedTreeCore`, write-through, kernel/page-first, host cache, with L3 disabled. Duplicate reclaim was disabled in both arms.

Both runs returned one successful official benchmark result. Captured actual token-ID fixtures are byte-identical (SHA-256 `573234fee9245c46bf0a6b7f5a9838acc79191f06069f4f08a59a5c64d237b3e`); both arms completed 4,096/4,096 output tokens and had 0/32 early stops. Both realized device capacities matched the frozen M02 values: Full 1,123,829 and SWA 40,960 tokens, with the same request and compute settings. The L1+L2 extension binary/source/Torch identity is in `run-output-retry1/l1-l2/rust-extension-identity.json`.

Omitting explicit `--hicache-ratio` left auto-sizing enabled: requested default 2.0 resolved to 0.2749737. The L1+L2 server allocated Full Host=309,024 and SWA Host=11,263 tokens; pool allocation log recorded 2.53+1.85 GB. L3 storage backend is null. Server info, actual capacity fields, and pool logs are preserved under each arm.

## Results

| Metric | L1 | L1+L2 | Delta (L1+L2 − L1) |
|---|---:|---:|---:|
| Latency (s) | 13.2235 | 13.0005 | -0.2230 (-1.69%) |
| Input throughput (tok/s) | 3,124.63 | 3,195.58 | +70.95 (+2.27%) |
| Output throughput (tok/s) | 1,474.21 | 1,468.93 | -5.28 (-0.36%) |
| Overall throughput (tok/s) | 2,787.76 | 2,835.57 | +47.81 (+1.72%) |
| Last TTFT (s) | 10.4870 | 10.2542 | -0.2328 |
| Last generation throughput (tok/s) | 1,497.84 | 1,502.08 | +4.24 |
| Steady-state output throughput (tok/s) | 1,475.27 | 1,470.18 | -5.09 (-0.34%) |
| Cache hit rate | 0.0002 | 0.0002 | 0 |

L1+L2 recorded 11,170 Full and 11,170 SWA backup tokens, 1,921,597,440 D2H backup bytes. This is transfer activity, not proof of a restored Host hit; measured hit rate was effectively zero. The throughput results are small and mixed and characterize only this one-batch workload.

## Cleanup and evidence

Both arm status files are `DONE`; each has empty port/process leftovers and confirmed cleanup. After the run, GPU memory returned to 1 MiB, ports 31650/31651 were closed, and `/tmp/f1-r16b-gpu-exclusive.lock` was free. Full logs, metrics, fixtures, outputs, server_info, capacity and extension identity are under `run-output-retry1/`.

The first run-output directory preserves the preflight-only client-argument failure (no prompts sent). During the successful run, the runner initially used an incorrect requested-vs-resolved HiCache ratio assertion after the official L1+L2 client had completed. That assertion was corrected to validate the resolved ratio against pool allocations. Initial post-run validation also looked for synthetic `completed_output_tokens`/`early_stopped_requests` in the raw client output; the official fields are `total_output_tokens`/`num_early_stopped`. The runner now handles failures under `set -e`, uses those official result fields for pair acceptance and requires both arms to have `DONE` status; reusable saved-evidence validation passes and regenerated `paired-summary.json`. No performance workload was repeated to change the measured outcome.
