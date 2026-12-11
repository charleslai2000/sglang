# M04 T001 — L3 Extent Storage migration

Status: ACTIVE

## Work area
`/home/ubuntu/workspaces/3rdparty/sglang-1.0`, branch `v1.0-3090-gemma4`. Historical `../sglang-hicache` source is read-only. GPU lock: `/tmp/f1-r16b-gpu-exclusive.lock`.

## Objective
Establish a native L3 baseline, migrate Extent storage into SGLang v1.0's storage backend interfaces, make hybrid Full/SWA persistence transactional, and validate recovery/reclaim and paired storage behavior without changing M02 compute settings or M03 Rust TreeCore.

## Inputs
- `../goal.md` M02 frozen configuration and explicit quality/equivalence caveat.
- `../../sglang-1.0-gemma4-12b-l1-cache-migration/runs/M03-CLOSEOUT-20261210.md` and commits `f9cc74fee1`, `f36a97ecfa`, `746df7c368` (already pushed; no M03 rerun).
- Read-only legacy Extent sources under `../sglang-hicache/python/sglang/srt/mem_cache/storage/extent/`; original backend/allocator commit `e281df36359904a05980275613f38954e1b9c349`; T019.2 checkpoint/close fix `fe04ad4d88f1fefe7f707aa78e72bc6fd6f1d7c8`; group transaction code `e2f272f193ec90ccf2657de1616b86fb73459b9d`; later WAL checkpoint signal change `1ab91c507dc5a8cf41f23dfb1e8968f858ffd42c`.
- User-provided E052 refs `fe82c69d99` and `a1f4f7c913` do not resolve in the historical object database; do not rely on them or infer their content.
- v1 integration: `python/sglang/srt/mem_cache/storage/backend_factory.py`, `hicache_storage.py`, `python/sglang/srt/managers/cache_controller.py`, `hybrid_cache/hybrid_cache_controller.py`, Host pool implementations and storage tests.

## Completion
- [x] Run native write-through baseline using official fast_file + `page_first_direct`, isolated namespace and `rank-suffix` keys. Store 4K/8K prefixes, flush, restart service and verify L3→Host→Device restore. Evidence and shutdown caveat are in Result.
- [ ] Audit and map exact legacy allocator, generation, aggregation, WAL/Manifest, checkpoint, reclaim and T019.2/group-transaction behavior into current v1 boundaries; preserve namespace separation from all legacy files.
- [ ] Register Extent through `StorageBackendFactory`; use existing v1/v2 batch APIs and wire zero-copy page get/set based on current Host Pool page spans, pointers, sizes and layout, not legacy geometry.
- [ ] Create versioned namespace binding model, logical KV dtype, page size, Full/SWA layouts and format; reject mismatched identity and never read old Extent paths.
- [ ] Within existing `layout_lease`, transact all Full and SWA backup batches under one `group_id` carried through `HiCacheStorageExtraInfo.extra_info`; only commit after every batch/pool succeeds, then publish `completed_tokens` and per-pool success. Failure, exception, cancellation or stop aborts and publishes no partial frontier. Non-Extent backends retain current semantics.
- [ ] Implement legal v1.0 recovery-point intersection for `batch_exists_v2`, generation validation and existence-hint invalidation on reclaim; checkpoint on normal official close path.
- [ ] Test Full/SWA data integrity; normal restart and process-crash recovery; uncommitted group invisibility; allocator generation; aggregation and WAL/manifest/checkpoint; space recycle/reuse; missing/corrupt pages and failure fallback. Buffered I/O only.
- [ ] Compare equivalent fixed-prefix fast_file and Extent runs: TTFT, backend calls, bytes read/written, restored token/pages; label physical-cold vs OS-page-cache-warm state and do not equate warm reads with disk performance.
- [ ] Write final report, run relevant tests and final resource/cleanup checks, commit and push task-owned M04 changes only. Preserve unrelated M02 changes.

## Result
The first native baseline attempt (`native-baseline-20261210T204710Z`, HEAD `4dc4df728497c5b7dd504ee9099550e7d86faa20`) reached the server and initialized official `fast_file` with `page_first_direct`, but exited on the first write-through backup before any storage write, flush, restart or recovery. The selected SM86 `common_ops.so` (SHA256 `4e8c8618a2762756f56352a4827a662120008ac2662952b3b56e80d9f633f9e0`) is GGUF-only and lacks `transfer_kv_all_layer_direct_lf_pf`; this was an incomplete operator artifact, not demonstrated FastFile incompatibility. Diagnosis: `runs/native-baseline-20261210T204710Z/diagnosis.md`.

Attempt `native-baseline-20261210T211000Z` wrote and flushed Full/SWA, then restored 4K after a cold process restart with storage/prefetch 4095, Host→Device load-back 5118 and matching greedy ID `[236771]`. It stopped at a probe assertion requiring Host and Device hit-detail fields on an L3-origin lookup, before issuing 8K restore. Group-wide TERM also interrupted shutdown. This partial attempt is not accepted; see `runs/native-baseline-20261210T211000Z/diagnosis.md`.

**Accepted native recovery baseline:** `runs/native-baseline-20261210T213000Z/output/restore-verdict.json` has `pass: true`. Official `fast_file` initialized both Full and SWA host pools with `write_through`, `page_first_direct`, direct I/O, `wait_complete`, and `rank-suffix` keys in isolated namespace `output/official-l3-store/`. Prime and cold-process restore used identical independent deterministic prompts: 4K SHA256 `dee6cc54106f8b5e83909eeb42ddddaa0e3a162aaa0593c6976feec1bd7717f9`; 8K SHA256 `c99e751c1e12b1eb5e42a1ae50d0a1a4ecd7c5935c10836b5730ff824ead8c2e`. Both restore requests returned greedy ID `[236771]`; 4K restored 4095 cached tokens with 4095 storage-prefetch and 5118 Host→Device load-back tokens; 8K restored 8191 cached tokens with 8191 prefetch and 9213 load-back tokens (8190 storage-detail, 1 host-detail token). Prime recorded 12,288 backup tokens, 19,456 pages and 1,275,224,064 backup bytes; namespace inventory was 19,458 files / 1,275,396,096 bytes. Frozen M02 settings/capacities were checked in both phases: Full 1,123,829; SWA 40,960; host-sizing request 2.0 resolved to 0.331 (prime) / 0.326 (restore).

Shutdown is phase-specific: restore log includes `Application shutdown complete` and `Finished server process`. Prime got launcher TERM but detokenizer exited `-15`, triggering SIGQUIT diagnostics; shell output reported its timeout wrapper `Killed`. Thus prime was not an application-level orderly shutdown and is not claimed as such. Both process groups were reaped, both post-stop process/port files are empty, overall wrapper says `DONE`, exit 0 / cleanup exit 0, GPU returned to 1 MiB and designated lock is free. The distinct-process storage recovery is demonstrated, but the orderly-shutdown criterion is not fully met for prime; resolve whether a clean prime teardown is required by the final acceptance interpretation before closeout.

A task-local SM86 supplemental library was built from exact v1.0 `transfer.cu`, registering direct all-layer backup and per-layer restore ops alongside (not replacing) GGUF `common_ops.so`. Its SHA256 is `caa4141565b6d766aaf66ec00776f3e279886c7af6885fd57ebfd12ac8a3d5ef`; GGUF operator hash remains `4e8c8618...f9e0`. Parent and spawned-child registrations were validated in `runs/kvcacheio-aux/`; the successful baseline exercised the ops in real backup/restore traffic.

The v1.0 worktree has no Extent implementation yet. `StorageBackendFactory` and stable-layout controller integration points have been mapped. Legacy source commits above resolve in the read-only repository; the E052 short refs do not. No Extent implementation, crash-recovery evidence, paired Extent benchmark, M04 implementation commit or push exists yet.

Narrow API/WAL slice (2026-12-10): `HiCacheStorage` now has optional `open_group` / `commit_group` / `abort_group` defaults and `HiCacheStorageFailureInjector` forwards these operations. Injected `open_group` failure raises rather than returning `None` (the unsupported/no-op sentinel), so a future transaction caller cannot mistake failure for success. Corrected the `batch_exists_v2` docstring headings/wording. No group API call sites exist yet; this does not implement Full/SWA atomic backup. `git diff --check` and `python3 -m py_compile python/sglang/srt/mem_cache/hicache_storage.py` passed; no tests or runtime workloads were run in this slice. Proxy behavior, injection, backend transaction semantics, and callers still require focused tests before integration/acceptance.

## Remaining
Continue the exact legacy-source-to-v1 mapping and implement Extent, atomic Full/SWA group persistence, legal joint recovery, generation-safe reclaim, and targeted tests. Preserve the tested supplemental AOT library and GGUF artifact. Before any further GPU work, inspect active workloads/resources, then acquire `/tmp/f1-r16b-gpu-exclusive.lock`; the previous baseline has ended and released it. No M04 implementation commit or push has been made.
