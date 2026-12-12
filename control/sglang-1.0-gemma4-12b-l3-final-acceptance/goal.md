# M06 — Three-tier HiCache final performance acceptance

Status: COMPLETE (2026-12-12)

## Goal

On branch `v1.0-3090-gemma4`, starting from the M04/M05 baseline
`55ec8e7064`, run the final six-cell three-tier HiCache performance matrix on
the frozen Gemma4 12B Q4_0 GGUF production path. Reuse the original T019.2
workload fixture and compare L1, L1+L2, and L1+L2+Extent under matched host
capacity. This round establishes the acceptance baseline; it does not add a
new optimization algorithm or require L3 to win every workload.

## Frozen production configuration

- Official Gemma4 12B QAT Q4_0 GGUF, M02 accepted compute path.
- FP8 E5M2 KV; device Full capacity 1,123,829 tokens; SWA 40,960 tokens.
- `--chunked-prefill-size 2048`, `--max-running-requests 32`,
  `--swa-full-tokens-ratio .8`, full decode CUDA Graph, no prefill graph.
- Native Rust TreeCore; M04 Extent buffered IO; M05 recovery reliability.
- Duplicate reclaim remains off (`SGLANG_HICACHE_SKIP_HOST_DUPLICATE_RECLAIM=1`).
- No change to scheduler, allocator ownership, reclaim policy, or Extent format.

## Matrix

Sequential cells, each on a fresh service and independent initial state:

| workload | shape | L1 | L1+L2 | L1+L2+Extent |
|---|---|---:|---:|---:|
| C-8 | 40 clients x 20 rounds, 1,024/256 | 1 | 1 | 1 |
| Long | 96 clients x 5 rounds, 5,000/256 | 1 | 1 | 1 |

Shared fixture: T019.2 `bench_multiturn`, seed 42, Poisson rate 8, max parallel
64, ShareGPT dataset, deterministic `--fixed-history-tokens` and request hash
log. L1 has hierarchical cache off. L2 has hierarchical cache with no storage
backend. L3 adds Extent with `write_back`, `wait_complete`, 8 GiB host budget,
32 GiB logical capacity, `max_size`, `min_free_space`, and `file_size` limits.
L2 and L3 must use the same actual host Full/SWA token allocation; verify from
service logs, not only argv.

## Completion

**Acceptance completed on 2026-12-12.** See `runs/M06-REPORT-20261212.md` and
`runs/m06-acceptance-20261212T024900Z/matrix-report.md` for measurements,
limitations, and evidence. L3 is a workload-scoped win (C-8) and a material
regression for the tested Long fixture; the Goal does not require universal
L3 benefit.

1. All six cells complete 100% of requests with zero failures, OOM, hang, or
   resource-ownership error.
2. Each cell records TPS, TTFT p50/p95/p99, TPOT, GPU duty, L1/L2/L3 effective
   reuse and recompute, Full/SWA D2H and H2D, storage write/read, Extent
   coverage/recycle/write amplification, capacity waits, prefetch failures and
   `prefetch_stalled`.
3. Query hit, actual prefetch, and finally accepted restore are separately
   attributed.
4. Normal request path and background persistence drain time are measured
   separately; no early teardown hides writes.
5. The final Extent path demonstrably participates in concurrent restore.
6. A final report gives the six-cell table, T019.2/T019.3 comparison, actual
   capacities, layer IO, persistence/write amplification, acceptance
   conclusion, residual risks, commit SHAs, and worktree state.

## Constraints

- Work only in `/home/ubuntu/workspaces/3rdparty/sglang-1.0`; `../sglang-hicache`
  remains read-only reference.
- GPU lock `/tmp/f1-r16b-gpu-exclusive.lock`, preflight, bounded execution,
  durable logs, cleanup.
- Preflight real disk need. Do not shrink production GPU pools, delete accepted
  historical evidence, or substitute small diagnostics for acceptance.
- Do not use per-request `/flush_cache` to manufacture a colder/warmer cell.
- Keep M02/M03/M04/M05 accepted settings and artifacts; only this task's raw
  namespaces may be removed after evidence is captured.
