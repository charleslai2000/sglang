# M05 T001 — Recovery reliability and wait_complete stall

Status: COMPLETE (2026-12-11)

## Work area
`/home/ubuntu/workspaces/3rdparty/sglang-1.0`, branch `v1.0-3090-gemma4`; GPU lock `/tmp/f1-r16b-gpu-exclusive.lock`.

## Objective
Validate and, where reproduced, fix v1.0 native L3 prefetch recovery under missing/sidecar faults, capacity, cancellation, late ACKs and wait_complete no-progress, without replacing the native retry/ACK/ownership model.

## Inputs
- M04 accepted closeout and commits through `1937bb896f`.
- `python/sglang/srt/mem_cache/storage_prefetch.py`
- `python/sglang/srt/mem_cache/unified_radix_cache.py` (`_StoragePrefetchWait`, `_vote_prefetch_deadlines`, `_check_hybrid_prefetch_result`, `allocate_storage_hit`, `_drain_ack_prefetch`)
- `python/sglang/srt/mem_cache/hybrid_cache/hybrid_cache_controller.py` (`PrefetchOperation`, ACK paths)
- `python/sglang/srt/mem_cache/hicache_storage.py` (`HiCacheStorageFailureInjector`)
- Existing `test/registered/unit/mem_cache/test_storage_prefetch_lifecycle.py`, `test_buffer_mode_sidecar.py`, `test_hicache_sidecar_restore.py`, `test_hicache_backup_settlement.py`.
- V100 E051 ref is unreachable; no invented source.

## Completion
See `../goal.md` completion items 1–6.

## Result
COMPLETE. `wait_complete` no-progress detection now refreshes only on real
KV/sidecar progress, votes after the ACK drain via the existing rank-consensus
path, and retires with a distinct `prefetch_stalled` reason only after the
worker's `io_finished` confirmation. Late/duplicate final ACKs release the
untransferred tail once. All-or-nothing Full/SWA recovery and capacity/cancel
paths are preserved. CPU regressions, dependent suites, the M04 Extent suite,
a 7-round c32 stress with injector faults, and a matched c1 check pass.

## Remaining
No required work. Residual risks are recorded in
`../runs/M05-REPORT-20261211.md`: TP1/PP1 GPU only, no true OS-level hung read,
capacity rejection only in CPU tests, and no per-page Extent checksum.
