# M04 T001 — L3 Extent Storage migration

Status: ACTIVE

## Work area
`/home/ubuntu/workspaces/3rdparty/sglang-1.0`, branch `v1.0-3090-gemma4`. Historical `../sglang-hicache` source is read-only. GPU lock: `/tmp/f1-r16b-gpu-exclusive.lock`.

## Objective
Establish a native L3 baseline, migrate Extent storage into SGLang v1.0's storage backend interfaces, make hybrid Full/SWA persistence transactional, and validate recovery/reclaim and paired storage behavior without changing M02 compute settings or M03 Rust TreeCore.

## Inputs
- `../goal.md` M02 frozen configuration and explicit quality/equivalence caveat.
- `../../sglang-1.0-gemma4-12b-l1-cache-migration/runs/M03-CLOSEOUT-20261210.md` and commits `f9cc74fee1`, `f36a97ecfa`, `746df7c368` (already pushed; no M03 rerun).
- Read-only legacy Extent sources under `../sglang-hicache/python/sglang/srt/mem_cache/storage/extent/` at user-specified Gemma4 source `9cc7b886cb`; T019.2 checkpoint/close fixes at `fe04ad4d88`.
- User-provided E052 references `fe82c69d99` and `a1f4f7c913`; verify exact revisions before using. They were not initially present in either repository object database.
- v1 integration: `python/sglang/srt/mem_cache/storage/backend_factory.py`, `hicache_storage.py`, `python/sglang/srt/managers/cache_controller.py`, `hybrid_cache/hybrid_cache_controller.py`, Host pool implementations and storage tests.

## Completion
- [ ] Run native write-through/no-L3 changes absent baseline using fast_file + `page_first_direct` in independent namespaces; if official fast_file rejects the unified key scheme/current layout, record the mismatch and use official file backend without modifying it. Store 4K and 8K prefixes, restart service, and verify L3→Host→Device restore.
- [ ] Audit and map exact legacy allocator, generation, aggregation, WAL/Manifest, checkpoint, reclaim and T019.2/E052 behavior into current v1 boundaries; preserve namespace separation from all legacy files.
- [ ] Register Extent through `StorageBackendFactory`; use existing v1/v2 batch APIs and wire zero-copy page get/set based on current Host Pool page spans, pointers, sizes and layout, not legacy geometry.
- [ ] Create versioned namespace binding model, logical KV dtype, page size, Full/SWA layouts and format; reject mismatched identity and never read old Extent paths.
- [ ] Within existing `layout_lease`, transact all Full and SWA backup batches under one `group_id` carried through `HiCacheStorageExtraInfo.extra_info`; only commit after every batch/pool succeeds, then publish `completed_tokens` and per-pool success. Failure, exception, cancellation or stop aborts and publishes no partial frontier. Non-Extent backends retain current semantics.
- [ ] Implement legal v1.0 recovery-point intersection for `batch_exists_v2`, generation validation and existence-hint invalidation on reclaim; checkpoint on normal official close path.
- [ ] Test Full/SWA data integrity; normal restart and process-crash recovery; uncommitted group invisibility; allocator generation; aggregation and WAL/manifest/checkpoint; space recycle/reuse; missing/corrupt pages and failure fallback. Buffered I/O only.
- [ ] Compare equivalent fixed-prefix fast_file/file and Extent runs: TTFT, backend calls, bytes read/written, restored token/pages; label physical-cold vs OS-page-cache-warm state and do not equate warm reads with disk performance.
- [ ] Write final report, run relevant tests and final resource/cleanup checks, commit and push task-owned M04 changes only. Preserve unrelated M02 changes.

## Result
Not started. Initial source audit confirms StorageBackendFactory already registers official fast_file and file, `fast_file` rejects `_unified_suffixes`, and HybridCacheController already has a stable-layout backup hook that backs up sidecar pools and KV sequentially with per-backend completion behavior. This is an Extent-only atomicity gap to address without altering other backends. The required lock path is known; perform fresh resource preflight before any GPU cell.

## Remaining
The native baseline, legacy-source audit, implementation, acceptance tests, paired cells and final report remain. The user-specified E052 abbreviated SHAs require exact source resolution before claiming reuse. No L3 data has yet been read or written by an M04 run.
