# Matched restore I/O — FastFile vs Extent (OS-page-cache warm)

Date: 2026-12-11
Extent fixture: `runs/extent-warm-replay-20261211T100800Z/`
FastFile fixture: `runs/fast-file-warm-replay-20261211T102000Z/`
Source namespaces: `runs/paired-performance-20261211T073000Z/{extent,fast_file}/storage`

## What is matched

Both fixtures use:

- the same preserved paired-run prompts (4K SHA256 `dee6cc54…17f9`, 8K `c99e751c…8c2e`), independently seeded; they match only at BOS;
- the same frozen M02 config, `page_first_direct`, `write_through`, `wait_complete`, rank-suffix keys, 4,096/8,192-token restore probe;
- a fresh service process on a **sparse copy** of the preserved backend namespace, so the source was never opened;
- the corrected syscall tracer with the scheduler comm filter, and a clean stop/port/GPU/lock check.

Both are **OS-page-cache-warm** observations, not physically cold media reads. The FastFile copy is 1.2 GiB in 19,458 files; the Extent copy is 1.7 GiB sparse (19,458 replayed entries, 15 committed groups).

## Functional and timing

| metric | Extent 4K | FastFile 4K | Extent 8K | FastFile 8K |
|---|---|---|---|---|
| restored cached tokens | 4,095 | 4,095 | 8,191 | 8,191 |
| storage-prefetch hit tokens | 4,095 | 4,095 | 8,191 | 8,191 |
| Host→Device load-back tokens | 5,118 | 5,118 | 9,213 | 9,213 |
| greedy output | `[236771]` | `[236771]` | `[236771]` | `[236771]` |
| trigger TTFT (includes prefetch) | **1.602 s** | **18.923 s** | **2.889 s** | **29.670 s** |
| restored-prefix replay TTFT | 0.130 s | 0.128 s | 0.130 s | 0.136 s |

The replay TTFT excludes the storage wait; the trigger TTFT is the meaningful restore-latency comparison. In this warm-cache pair Extent returns the restore-trigger first token 11.8×/10.3× sooner at 4K/8K. The original paired run's cold-process triggers showed the same order (Extent 1.546/1.740 s; FastFile 11.811/19.873 s), so this is not an artifact of the copy.

## Syscall / byte totals

Aggregated from the run-local tracer snapshots; no kernel, physical-device, or page-cache readahead accounting.

| operation | Extent | FastFile |
|---|---|---|
| data/page read calls | 3,434 `data_file.preadv` | 14,332 `page_file.readv` |
| bytes requested = returned | 499,441,664 | 435,863,552 |
| page open calls | 1 `data_file.open` | 14,332 `page_file.open` |
| page stat calls | — | 24,584 `page_file.stat` |
| page write calls | 395 `data_file.pwritev` / 64,094,208 B | 0 observed (`backuped_tokens_total=+1`) |
| WAL | 2 `pread` / 4,771,086 B; 18 `pwrite` / 54,237 B; 11 `fdatasync` | n/a |
| metadata | 2 open, 2 rename, 1 fsync | 2 `storage_other.stat` |

Extent's 395 writes / 64.1 MB are dominated by the 63.58 MB startup reclaim relocation of 389 live refs (388 SWA + 1 Full), plus probe/metadata writes; they are not a backup of the restored prompts. Both backends report `backuped_tokens_total=+1` for the one-token probe request; FastFile's write path was not visible to the tracer.

## Why Extent reads more bytes with far fewer calls

Extent requested exactly 63,250,432 B more than FastFile (14.5%), equal to 386 SWA pages of 163,840 B, plus 8,192 B (one Full page). The 4K restore read the equivalent of 1,410 SWA pages while only 1,023 were loaded back; the 8K restore read 1,024. The extra 387 SWA/Full pages correspond exactly to the 389 refs relocated at startup, but the over-read is not duplicate replay keys: all 19,458 replayed keys are unique and the same replay returns complete 4K/8K prefixes. It is consistent with the 4K SWA transfer's trailing window being wider than the pages actually loaded back. Extent still issues 4.2× fewer read syscalls because it merges contiguous page ranges; FastFile opens and reads one file per page plus a separate `stat`.

This is a read-amplification observation, not a correctness defect in the replay fix. Do not change scheduler/SWA staging behavior under M04; it is M02-frozen.

## Limits

- Warm page cache; no drop-caches, no physical-media counters, no cold-cache claim.
- Copies of a mutated paired namespace, not fresh primes. They are labeled replay fixtures.
- FastFile used `read_workers=1`; Extent uses buffered aggregated I/O. Both used the same server config and probe.
- One pair per size; not a throughput benchmark.
- `hicache_backup_bytes_total` is not used as an L3 byte measure.
