# M04 — Gemma4 12B L3 Extent Storage migration

Status: ACTIVE

## Goal
On branch `v1.0-3090-gemma4`, add and validate a native Extent L3 storage backend integrated with the accepted M03 Rust TreeCore and frozen M02 Gemma4 compute configuration. Establish the native three-tier baseline first; then migrate the legacy Extent allocator, generation-safe index, aggregated I/O, WAL/manifest/checkpoint and reclaim behavior into the current storage-backend interface. Add atomic Full+SWA storage group persistence and legal joint recovery without changing other backends or introducing Scheduler, TreeCore, or allocator ownership.

## Scope and constraints
- Work only in `/home/ubuntu/workspaces/3rdparty/sglang-1.0`, branch `v1.0-3090-gemma4`; push only task-owned commits to `origin/v1.0-3090-gemma4`. Keep `../sglang-hicache` read-only. M03 commits are already pushed at `746df7c368` and must not be replayed or requalified.
- Preserve M02 frozen compute settings and its limited quality/equivalence caveat. Preserve M03 native Rust TreeCore and keep `SGLANG_HICACHE_SKIP_HOST_DUPLICATE_RECLAIM=True`; no compute, quality, capacity, reclaim-policy, scheduler, or allocator-owner changes.
- Before implementation, measure a real native L1+L2+L3 recovery route using official `fast_file`, `write_through`, `page_first_direct`, and an isolated storage namespace. Use fixed 4K/8K prefixes, finish backups, restart the service, and prove actual L3→Host→Device recovery. `fast_file` rejects the unified key scheme in current source. If the production layout cannot use it, perform the baseline with official `file` backend; do not modify either official backend to force compatibility.
- Port from the exact available legacy source: Gemma4-era Extent storage code, T019.2 checkpoint/close fixes, and E052 group-commit/joint-recovery work. Preserve allocator, generation, aggregated I/O, WAL/Manifest, checkpoint and space-reclaim semantics. Record exact source commit/file identities; a named short SHA that cannot be resolved is not evidence.
- Register the backend through `StorageBackendFactory`. Reuse current `batch_get/set_v1/v2` APIs and connect `page_set/get_zero_copy`; determine bytes from the registered Host Pool's actual page spans/buffer metadata/layout, never hard-coded legacy geometry.
- Create a new independent namespace identity binding model, logical KV dtype, page size, Full/SWA layouts and format version. Never open legacy Extent data directories.
- Make Full and SWA backup one group transaction inside the existing host-pool `layout_lease`: open group, associate all batched v1/v2 writes through `HiCacheStorageExtraInfo.extra_info.group_id`, commit only when every participant succeeds, then publish `completed_tokens` and per-pool successes. Any short write, error, exception or stop aborts the group and publishes no partial restore frontier. Other backends retain existing behavior.
- Implement `batch_exists_v2` using the legal recovery-point intersection semantics in v1.0, preserve generation validation, and invalidate positive existence hints after reclaim. Normal close must checkpoint via the standard backend close lifecycle. Begin with buffered I/O only; no `O_DIRECT` optimization or power-loss durability acceptance.
- Acceptance: Full/SWA write and byte-correct restore; normal restart; process-crash recovery; uncommitted groups invisible; repeated-space reuse/reclaim; missing-page and failure fallback; and same-prefix fast_file-versus-Extent TTFT, I/O call count, bytes read/written, and restore volume. Treat OS page-cache hits as warm-cache results, not physical disk performance. Add no power-loss guarantee or scheduler optimization task.
- Preserve unrelated M02 dirty/untracked work. Do not stage the worktree wholesale. Commit and push coherent task-owned changes as milestones.

## Completion
1. Native L3 baseline captured with actual backend, layout, namespace, frozen compute settings, no-L3 exclusion checked, 4K/8K backup, process/service restart, and verified L3→Host→Device restore.
2. Extent migration has explicit source-to-v1 mapping and tests for allocator/generation, aggregated I/O, WAL/manifest, checkpoint, space reclaim and namespace isolation.
3. Grouped Full/SWA persistence cannot expose incomplete transactions; successful commit publishes the complete joint recovery frontier; failures/stop abort without partial publication.
4. Normal restart, process-crash recovery, uncommitted-group invisibility, missing-page/failure fallback and repeated space reuse pass.
5. Matched fast_file/Extent cells use identical fixed prefixes/config, with TTFT, I/O count, bytes and restore volume; cold and OS-page-cache-warm observations are separately identified.
6. Final report records reused/upstream versus migrated code, transaction/recovery/reclaim results, paired backend measurements, limitations, acceptance, commit SHA(s), remote sync and residual worktree state.
