# T002 — Extent L3 SWA direct-read final evidence (2026-12-14)

## Disposition

**Done — evidence supports a default-on recommendation for compatible Gemma4 Extent SWA Host Pools.** The feature remains opt-in/default-off in this commit (`SGLANG_HICACHE_EXTENT_DIRECT_SWA_READ = EnvBool(False)`); B explicitly enabled it. No persistence format, WAL, GC, scheduling, ownership or Rust TreeCore changes; no M06 rerun; T001 tags and conclusions unchanged.

- T001 baseline: `7d94a09f3509c5400a32fd220ec0f263506c2414`
- Final code commit: `846e29d2c6d77064e248be586574671d47d8cd07` (on top of `2f2f3b2a830278607745302c27b15923098c3b69`, `4157ca7c599ea176af182c19a5a3a4ea60560218`), pushed to `origin/v1.0-3090-gemma4`.
- Fixed tag: `t002-swa-direct-read-final-20261214` (annotated, pushed) points to final code commit `846e29d2c6d77064e248be586574671d47d8cd07`.
- Final review diff (`runs/T002-SWA-DIRECT-READ.diff`, 519 lines): SHA-256 `4b6a5bcc372034bb82aa42124b22ed22ffbbf3d78982af7975e35c958f96781d`.
- Full evidence bundle: `/data/tmp/l3-async-prefetch-overlap-20261212/t002-serving-ab-20261214T200000Z/` (`final/T002-FINAL-REPORT.md`, `AUDIT-CORRECTNESS-SUMMARY.json`, `arms/performance/summary.json`, `arms/timing/timing-summary.json`).

## Production applicability and correctness

- Actual production Gemma4 process: device KV dtype FP8 E5M2; SWA Host Pool is `MHATokenToKVPoolHost`, page size 1, `page_first_direct`, CPU contiguous/pinned `torch.uint8` backing; `size_per_token=163840` total K+V; `get_page_buffer_meta` gives separate disjoint K/V ranges with 81,920-byte blocks/stride. MHA pool has `shared_allocation_domain = None`; guards preserve safe fallback.
- Commit `846e29d2c6` restricts direct reads to CPU-contiguous arenas and adds CUDA-conditional rejection test.
- Production-process A/B audit on existing fixed Extent store: 4K/8K restored exact L3 source 4,095/8,191 tokens (`device=0, host=0`), oracle outputs `[874]`/`[818]`; **2,046/2,046 cached SWA pages had identical hashes between staging and direct**. B logged 2/2 direct calls, 1,023/1,023 pages success per length. Full/SWA Extent requested bytes matched exactly across A/B.
- Existing unit oracle coverage (`test_swa_direct_read_matches_flat_page_oracle`) and fallback/short-read/generation/overlap tests pass; full Extent backend suite result is in `/tmp/t002-pytest-final.log` and `final/pytest-final.log`.

## Six-pair fixed-fixture serving A/B (3 alternating pairs per length)

Same frozen 4K/8K IDs, Extent store, model args/capacity/threads/transports; target-only 1,024-token generation; no T001 overlap tracing. A = direct off, B = direct on. All 12 cells had exact L3 source, matched existing greedy oracle, and identical A/B 1,024-token output hashes. B direct calls were all true (1,023/1,023 pages per cell).

| Length | Pair | A TTFT s | B TTFT s | A prefetch wait s | B prefetch wait s | A TPOT ms | B TPOT ms |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 4096 | 1 | 1.7635 | 0.6124 | 1.4490 | 0.2931 | 11.112 | 11.119 |
| 4096 | 2 | 1.7339 | 0.5747 | 1.4145 | 0.2688 | 11.120 | 11.120 |
| 4096 | 3 | 1.6930 | 0.5824 | 1.3804 | 0.2671 | 11.123 | 11.415 |
| 8192 | 1 | 1.8912 | 0.7222 | 1.4537 | 0.2827 | 11.504 | 11.507 |
| 8192 | 2 | 1.9408 | 0.7165 | 1.5036 | 0.2987 | 11.508 | 11.506 |
| 8192 | 3 | 1.9510 | 0.7180 | 1.5085 | 0.2989 | 11.506 | 11.509 |

- 4K TTFT paired B−A **−1.1403 s** (SD 0.0260, −65.9%); 8K **−1.2088 s** (SD 0.0347, −62.7%).
- TPOT: 4K +0.0996 ms (SD 0.1675; one replicate outlier), 8K +0.0011 ms (SD 0.0027): no degradation/improvement claimed.
- Exported `storage_prefetch_wait` paired delta: 4K −1.1383 s; 8K −1.1952 s; `prefill_latency` unchanged within noise.
- Full/SWA read bytes unchanged across cells: 4K Full 33,546,240 B, 8K Full 67,100,672 B, SWA 167,608,320 B per cell.

## Component attribution

Temporary run-local timing hook (not production instrumentation; separate `TIME-A/TIME-B` pair, both exact L3 source/outputs) across 4K+8K restores:

- SWA staging A: read phase 337.12 ms (`pread_full` 95.92 ms, index-lock wait 0.003 ms, hold 4.02 ms, allocation/verify residual 237.18 ms) plus **2,937.18 ms staging after read** (dummy alloc 1.40 ms, scatter 1,827.22 ms, dummy copy/loop residual 1,108.56 ms). B removes staging; direct total 131.97 ms (`preadv_full` 100.79 ms, lock wait 0.008 ms, hold 4.32 ms, residual 26.85 ms).
- Full v1 reads unchanged: 1,035 `preadv` calls / 100,646,912 B in both (summed syscall times 280.68 vs 257.76 ms, run noise).
- All-restore Extent index-lock wait is negligible: A 0.208 ms / 200 acquisitions, B 0.238 ms / 202.

## Limitations

Buffered local reads, not physical-media I/O; T001 hidden-wait/causal-device-overlap/profiler-perturbation conclusions remain unverified. Measurements apply to audited Gemma4 MHA SWA page-size-1/page-first-direct geometry; unsupported pools/layouts/overlaps retain staging fallback. One external interruption occurred after 4K pair3 A; deterministic resume validated and skipped completed cells without duplication. All GPU work used `/tmp/f1-r16b-gpu-exclusive.lock`; final cleanup: no service/listener, GPU 1 MiB/0%, lock available.
