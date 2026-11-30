# T019.2 — Hybrid KV residency and recovery

Baseline `e9cffd6131`. Frozen: SWA 40,960, Full pool, all compute optimisations. Forbidden:
enlarging SWA, sweeping capacity ratios, modifying compute kernels, rebuilding the cache
framework. Report: `runs/T019.2-HYBRID-RESIDENCY.md`.

| # | item | state |
|---|---|---|
| 1 | audit #34653 out-of-window slot freeing; reuse existing mechanisms | **DONE** — mechanism present and default-on (`SGLANG_OPT_UNIFIED_CACHE_FREE_OUT_OF_WINDOW_SLOTS=True`, insert path `unified_radix_cache.py:3586`, decode eviction every 128 steps); no port, no change |
| 2 | host SWA backup failure: `host_lock_ref` vs IO lifecycle, release completed locks, reclaim inactive windows with an L3 copy | **DONE (code+tests)** — root cause: backed-up nodes that still own their device window are never inserted into the host LRU, so `drive_host_eviction` cannot see them; new `SWAComponent._reclaim_host_duplicates` + `swa_host_duplicates` index; probe shows 0 drops vs T017's 15 |
| 3 | Extent manifest written on normal exit; `backend.close()`; index readable after restart | **DONE (code+tests+service)** — 30 s WAL checkpoint by default, `close_storage_backend()` on release; probe manifest 1,481,276 B / 7,432 entries, parsed after restart |
| 4 | L2 restore + cross-process L3 cold restore at target SWA capacity; Full/SWA contents, numerics | **PARTIAL / BLOCKED** — write side correct; restore still `restore_recompute cause=no_material` with `prefetch_issued=0`, i.e. the restore-side query gate declines before any storage read. Open defect. |
| 5 | paired L1 / L1+L2 / L1+L2+L3 on C-8 40×20 and T010 long | **NOT RUN** — depends on §4; `T007_HICACHE_MODE=off\|l2\|on` already provides the arms |
