# M04 T001 — L3 Extent Storage migration

Status: COMPLETE WITH LIMITATIONS (RC2 2026-12-12)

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
- [x] Audit and map exact legacy allocator, generation, aggregation, WAL/Manifest, checkpoint, reclaim and T019.2/group-transaction behavior into current v1 boundaries; preserve namespace separation from all legacy files.
- [x] Register Extent through `StorageBackendFactory`; use existing v1/v2 batch APIs and wire zero-copy page get/set based on current Host Pool page spans, pointers, sizes and layout, not legacy geometry.
- [x] Create versioned namespace binding model, logical KV dtype, page size, Full/SWA layouts and format; reject mismatched identity and never read old Extent paths.
- [x] Within existing `layout_lease`, transact all Full and SWA backup batches under one `group_id` carried through `HiCacheStorageExtraInfo.extra_info`; only commit after every batch/pool succeeds, then publish `completed_tokens` and per-pool success. Failure, exception, cancellation or stop aborts and publishes no partial frontier. Non-Extent backends retain current semantics.
- [x] Implement legal v1.0 recovery-point intersection for `batch_exists_v2`, generation validation and existence-hint invalidation on reclaim; checkpoint on normal official close path.
- [x] Test Full/SWA data integrity; normal restart and process-crash recovery; uncommitted group invisibility; allocator generation; aggregation and WAL/manifest/checkpoint; space recycle/reuse; missing-page and short-read failure fallback. The format has no per-page checksum, so arbitrary corruption is not detectable. Buffered I/O only.
- [x] Finish paired storage qualification. Warm-cache matched restore cells are in `runs/extent-warm-replay-20261211T100800Z/` and `runs/fast-file-warm-replay-20261211T102000Z/` with TTFT, I/O counts, bytes and restore volume; cold trigger/replay observations from the original paired run are separately identified. Physical-media cold I/O was not measured.
- [x] Write final report, run relevant tests and final resource/cleanup checks, commit and push task-owned M04 changes only. Preserve unrelated M02 changes.

## Closeout 2026-12-11

**Verdict:** M04 is complete for the Extent migration, Full+SWA transaction, recovery/reclaim, and warm-cache paired restore measurement. The only unmeasured cell type is physically cold media I/O; cold TTFT/volume and warm I/O are identified separately.

Task-owned commits: `b91f84791e` (group API), `cc8ccd9a08` (Extent migration + grouped Full/SWA backup), `832a2d3773` (replay reclaim fix + regressions), `b467a9484b` (closeout reports/runners), `48d1fc57b5` (read-amplification attribution correction). `origin/v1.0-3090-gemma4` contains task commits through `c8ef9fc515`; this documentation commit is later.

**Replay root cause and fix.** `replay_records` invalidated an entire committed group when `DROP_SLOT` removed one of its slots. In the paired namespace, group 4 (`GROUP_COMMIT` seq 320, 2,046 members) held 387 SWA in slot 1 and 1,086 Full in slot 2; reclaim relocated 389 live refs at seq 361 and dropped slot 1 at seq 363. The old replay deleted the surviving Full `[1025..2047]` range and 578 SWA pages, so the warm 4K query folded to one page. The fix filters each group to members whose `extent_id` is not the dropped slot and installs entries in WAL commit order (a later ungrouped rewrite wins over an earlier group commit). Exact RCA: `runs/paired-performance-20261211T073000Z/warm-restore-rca.md`.

**Verification.** Against the preserved WAL, fixed replay at seq 405 returns 4K 4,096/4,096 and 8K 8,192/8,192 (old replay: 4K prefix 1,025). A fresh service on a sparse copy restored 4,095/8,191 tokens with output `[236771]`, storage and Host prefetch, and 5,118/9,213 load-back tokens (`runs/extent-warm-replay-20261211T100800Z/replay-verdict.json`). The source namespace hashes were unchanged. Tracer filter corrected to include `sglang::*` comm; the fixture captured 3,434 `data_file.preadv` / 499,441,664 B, 395 `pwritev` / 64,094,208 B (dominated by the 63.58 MB startup relocation), and 11 WAL `fdatasync`.

**Matched restore measurement.** Same prompts/config/4K-8K probe, separate service processes, OS-page-cache-warm copies:

| metric | Extent 4K | FastFile 4K | Extent 8K | FastFile 8K |
|---|---:|---:|---:|---:|
| trigger TTFT (includes prefetch) | 1.602 s | 18.923 s | 2.889 s | 29.670 s |
| restored-prefix replay TTFT | 0.130 s | 0.128 s | 0.130 s | 0.136 s |
| read calls | 3,434 | 14,332 | (combined) | (combined) |
| read bytes | 499,441,664 | 435,863,552 | (combined) | (combined) |
| restored tokens | 4,095 | 4,095 | 8,191 | 8,191 |

Extent returns the restore-trigger first token about 11.8×/10.3× sooner at 4K/8K with 4.2× fewer read syscalls, at the cost of 14.5% more bytes read: the excess is exactly 388 SWA pages plus one Full page, matching the 389 refs relocated at startup, which suggests those refs were read twice. That is a read-amplification observation, not a replay correctness defect; scheduler/SWA staging is M02-frozen and was not changed. Full record: `runs/matched-restore-io.md`.

**Tests.** Extent suite **139 passed, 1 skipped**. New regressions: partial committed-group survival across reclaim; later ungrouped rewrite wins; real `os._exit` crash with committed/uncommitted groups; short aggregate read = miss; short vectored read = miss. Dependent suites: grouped-backup controller 9, backup settlement 7, write-back ordering 2, unified HiCache regressions 8, storage format tag 6. Python compilation passed for `extent_metadata.py`, `extent_file_backend.py`, and the test file.

**Cleanup.** Fixture FastFile and Extent services both stopped and reaped; ports 31678/31679 free; GPU 1 MiB/0%; `/tmp/f1-r16b-gpu-exclusive.lock` free; no service/probe processes. Disk 6.2 GiB free at the end; artifacts preserved.

**Limitations.** No per-page checksum (arbitrary corruption is undetectable; short/missing reads become misses). Warm fixtures are copies of a mutated namespace, not fresh primes. No physical-media cold I/O or drop-caches. FastFile used one read worker; Extent uses buffered aggregated I/O. One pair per size. `recency_order` checkpoint indexes are applied to the post-replay entry list, so LRU order after replay may differ (eviction choice only).

## RC2 update (2026-12-12)
- [x] Fixed replay resurrection across overwrite/drop and commit/clear event order; added rollback-confirmed WAL transaction handling and poisoned namespace behavior for uncertain failures.
- [x] Final Extent suite: 142 passed, 1 skipped. New real Full/SWA separate-process Extent restart restored fixed 4K/8K prefixes, matched greedy output `[236771]`, and completed wrapper cleanup.
- [x] SM86 supplemental GGUF build recipe and install output path are versioned; finite-scale Q4_0/Q6_K CUDA oracle passed with zero max absolute error.
- RC2 report: `runs/RC2-CLOSEOUT-20261212.md`. RC1 tag/target and M06 measurements are unchanged; no six-cell matrix rerun.

## Remaining
- Physical-media cold I/O and a fresh-prime matched pair remain unmeasured; warm-cache matched I/O is the accepted evidence for item 5.
- Optional future work: reduce the 4K restore over-read (excess equals the 389 relocated refs) without touching frozen scheduler policy.
- Preserve all run artifacts. Unrelated M02/control worktree changes remain unstaged and must not be rewritten.

## Historical result (pre-closeout)

The log below records the investigation as it stood before the replay fix and the matched restore measurement. Statements about the warm failure being unresolved, 134 tests, or no Extent implementation are superseded by the Closeout section above.

**Implementation and recovery milestones:** commits `b91f84791e` and `cc8ccd9a08` are pushed and match `origin/v1.0-3090-gemma4`. The Extent backend is registered with format/page-size namespace isolation, buffered I/O, native-format WAL/manifest/checkpoint/reclaim behavior, and fail-closed Full+SWA group transaction integration. Latest focused Extent unit suite: 134 passed, 1 skipped; grouped backup (9), settlement (7), write-back ordering (2), unified HiCache regressions (8), file LRU (41), format tags (6), and py_compile passed. These do not substitute for all Goal crash/reclaim/failure criteria.

Real Gemma4 Extent restart recovery is accepted for fixed 4K/8K prompts: `runs/extent-recovery-20261211T071000Z/restore/probe.json`; both prompts recovered 4,095/8,191 cached tokens and greedy output `[236771]` after a service restart. Offline reopen reads sampled Full and SWA payloads successfully, but that probe opened/closed the backend and checkpointed/rotated the namespace; it was not read-only. Paired observations and unresolved warm restore are documented in `runs/paired-performance-20261211T073000Z/assessment.md`, with machine-readable partial evidence in `paired-summary.partial.json`. FastFile phases completed; Extent cold restart replay completed (4K/8K 0.1161/0.1341 s) but Extent warm repeat timed out after 180 s at one storage-hit token, 0 Host-prefetched and 0 load-back tokens. This is inconclusive regarding the backend. The exact-token audit found holes/non-prefix key presence in the post-run Extent manifest. Paired syscall snapshots are empty, so no I/O count/byte comparison is accepted. The detached log `detached-resume-scoped.log` reports an unexpected-EOF parser error from the runner version used in that execution. The current runner was inspected and `bash -n` passes; it has since been corrected to propagate probe failures and only mark phase success after a successful probe. The historical Extent warm phase nevertheless has a false `WARM_RESTORE_COMPLETE` marker because the previous runner version lost the client exit code. The corrected runner has not been exercised end-to-end; do not trust old markers without the probe artifact.

The first native baseline attempt (`native-baseline-20261210T204710Z`, HEAD `4dc4df728497c5b7dd504ee9099550e7d86faa20`) reached the server and initialized official `fast_file` with `page_first_direct`, but exited on the first write-through backup before any storage write, flush, restart or recovery. The selected SM86 `common_ops.so` (SHA256 `4e8c8618a2762756f56352a4827a662120008ac2662952b3b56e80d9f633f9e0`) is GGUF-only and lacks `transfer_kv_all_layer_direct_lf_pf`; this was an incomplete operator artifact, not demonstrated FastFile incompatibility. Diagnosis: `runs/native-baseline-20261210T204710Z/diagnosis.md`.

Attempt `native-baseline-20261210T211000Z` wrote and flushed Full/SWA, then restored 4K after a cold process restart with storage/prefetch 4095, Host→Device load-back 5118 and matching greedy ID `[236771]`. It stopped at a probe assertion requiring Host and Device hit-detail fields on an L3-origin lookup, before issuing 8K restore. Group-wide TERM also interrupted shutdown. This partial attempt is not accepted; see `runs/native-baseline-20261210T211000Z/diagnosis.md`.

**Accepted native recovery baseline:** `runs/native-baseline-20261210T213000Z/output/restore-verdict.json` has `pass: true`. Official `fast_file` initialized both Full and SWA host pools with `write_through`, `page_first_direct`, direct I/O, `wait_complete`, and `rank-suffix` keys in isolated namespace `output/official-l3-store/`. Prime and cold-process restore used identical independent deterministic prompts: 4K SHA256 `dee6cc54106f8b5e83909eeb42ddddaa0e3a162aaa0593c6976feec1bd7717f9`; 8K SHA256 `c99e751c1e12b1eb5e42a1ae50d0a1a4ecd7c5935c10836b5730ff824ead8c2e`. Both restore requests returned greedy ID `[236771]`; 4K restored 4095 cached tokens with 4095 storage-prefetch and 5118 Host→Device load-back tokens; 8K restored 8191 cached tokens with 8191 prefetch and 9213 load-back tokens (8190 storage-detail, 1 host-detail token). Prime recorded 12,288 backup tokens, 19,456 pages and 1,275,224,064 backup bytes; namespace inventory was 19,458 files / 1,275,396,096 bytes. Frozen M02 settings/capacities were checked in both phases: Full 1,123,829; SWA 40,960; host-sizing request 2.0 resolved to 0.331 (prime) / 0.326 (restore).

Shutdown is phase-specific: restore log includes `Application shutdown complete` and `Finished server process`. Prime got launcher TERM but detokenizer exited `-15`, triggering SIGQUIT diagnostics; shell output reported its timeout wrapper `Killed`. Thus prime was not an application-level orderly shutdown and is not claimed as such. Both process groups were reaped, both post-stop process/port files are empty, overall wrapper says `DONE`, exit 0 / cleanup exit 0, GPU returned to 1 MiB and designated lock is free. The distinct-process storage recovery is demonstrated, but the orderly-shutdown criterion is not fully met for prime; resolve whether a clean prime teardown is required by the final acceptance interpretation before closeout.

A task-local SM86 supplemental library was built from exact v1.0 `transfer.cu`, registering direct all-layer backup and per-layer restore ops alongside (not replacing) GGUF `common_ops.so`. Its SHA256 is `caa4141565b6d766aaf66ec00776f3e279886c7af6885fd57ebfd12ac8a3d5ef`; GGUF operator hash remains `4e8c8618...f9e0`. Parent and spawned-child registrations were validated in `runs/kvcacheio-aux/`; the successful baseline exercised the ops in real backup/restore traffic.

The v1.0 worktree has no Extent implementation yet. `StorageBackendFactory` and stable-layout controller integration points have been mapped. Legacy source commits above resolve in the read-only repository; the E052 short refs do not. No Extent implementation, crash-recovery evidence, paired Extent benchmark, M04 implementation commit or push exists yet.

Narrow API/WAL slice (2026-12-10): `HiCacheStorage` now has optional `open_group` / `commit_group` / `abort_group` defaults and `HiCacheStorageFailureInjector` forwards these operations. Injected `open_group` failure raises rather than returning `None` (the unsupported/no-op sentinel), so a future transaction caller cannot mistake failure for success. Corrected the `batch_exists_v2` docstring headings/wording. No group API call sites exist yet; this does not implement Full/SWA atomic backup. `git diff --check` and `python3 -m py_compile python/sglang/srt/mem_cache/hicache_storage.py` passed; no tests or runtime workloads were run in this slice. Proxy behavior, injection, backend transaction semantics, and callers still require focused tests before integration/acceptance.
