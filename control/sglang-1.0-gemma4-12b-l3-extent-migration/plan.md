# M04 Plan — L3 Extent Storage migration

## Current state
- M03 native Rust L1+L2/no-L3 acceptance is user-accepted. Commits `f9cc74fee1`, `f36a97ecfa`, and `746df7c368` are pushed; do not rerun M03 tests or GPU cells.
- M03 disposition remains duplicate reclaim default-off via `SGLANG_HICACHE_SKIP_HOST_DUPLICATE_RECLAIM=True`. PythonCore write-back parity is unresolved; do not change this policy in M04.
- v1.0 has official `fast_file`, `file`, `StorageBackendFactory`, pool-aware v1/v2 storage APIs, host buffer-page metadata and `HybridCacheController._page_backup_with_stable_layout` under `layout_lease`. Current `fast_file` explicitly raises for unified storage suffix keys and the controller routes both `fast_file` and `file` using the existing generic/zero-copy paths. Do not patch these official backends to force the baseline.
- The read-only sibling contains Extent source at `python/sglang/srt/mem_cache/storage/extent/`; exact old M04 references include `9cc7b886cb` and T019.2 `fe04ad4d88`. User also named E052 commits `fe82c69d99` and `a1f4f7c913`, which did not resolve in either local object database during initial lookup. Locate/verify those revisions via available refs/remotes or recover only with authorized source access; don't guess their contents.

## Frontier / ordered execution
1. **M03 push completed:** local HEAD and fetched `origin/v1.0-3090-gemma4` both equal `746df7c368458c71dda5b74a3ec1dc79b60b440c`. M02 unrelated worktree edits remain untouched.
2. Read exact legacy Extent implementation, tests and T019.2 fixes from the read-only sibling. Identify/verify E052 source history and inspect the v1.0 backend/transaction semantics before modifying production code.
3. Run the native baseline first under the designated GPU lock. Preflight current process tree, listener ports, GPU, host memory and lock ownership. Use frozen M02 compute settings, M03 Rust TreeCore, write-through, page_first_direct, separate temporary namespaces. Start with fast_file; if unified-key incompatibility is confirmed by current code/run, use built-in file. On fixed 4K and 8K prefixes verify backup completion, stop/reap service, relaunch against same store and prove L3→Host→Device restore. Record outputs and cleanup.
4. Map old Extent responsibilities to current `HiCacheStorage`, `StorageBackendFactory`, HostPool buffer metadata, `layout_lease`, and close path. Implement namespace/version validation, page-span transfers, allocator/generation, aggregation, WAL/Manifest/checkpoint, safe reclaim and existence-cache invalidation without changing ownership above storage.
5. Add Extent-only transaction support carried through existing `HiCacheStorageExtraInfo.extra_info`: open group while `layout_lease` is held; all Full/SWA batches join; verify every result; commit; only then publish completion/results. On failure/exception/stop abort and publish zero. Gate the behavior strictly to Extent so other backends preserve their behavior.
6. Implement the legal restore-point intersection and generation checks; test no visibility before commit, committed Full+SWA restore, process crash, normal close/checkpoint, repeated reclaim/reuse, missing/corrupt page and transaction failure/abort.
7. Run equivalent-prefix fast_file-or-file vs Extent cells, reporting TTFT, storage calls, byte counts, restore counts and cache state. Separate cold storage from OS page-cache-warm runs; no disk-performance claim from warm reads.
8. Update task/report/frontier with accepted measurements, push coherent task-owned commits, and leave M02 unrelated changes untouched.

## Durable artifacts
Task and run evidence live under `control/sglang-1.0-gemma4-12b-l3-extent-migration/`. GPU artifacts must record command, start time, process/task identity, deadline, actual service config, backend namespace and cleanup. Do not store large tensor dumps or copy old runtime artifacts as local qualification.
