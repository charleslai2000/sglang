# RC2 closeout — Extent WAL replay and SM86 startup

Date: 2026-12-12
Branch base / RC1 target: `6fe2f7149a48208f54de4ed7dabc2c5807998976`
RC1 annotated tag object: `ec5e32632344fc57f93f07c516f545489e1be21a`; tag target remains the base above.

## Scope and diff

RC2 is additive to RC1; no M06 matrix rerun and no edits to M06 acceptance results. The task-owned change is limited to:

- `python/sglang/srt/mem_cache/storage/extent/extent_metadata.py`: replay visibility events in WAL order, folding ungrouped/group commits, `DROP_SLOT`, and `CLEAR` in time order; reject checkpoint entries outside live slot generations. Fixes the overwrite → drop overwritten slot → restart stale-key resurrection case.
- `python/sglang/srt/mem_cache/storage/extent/extent_file_backend.py`: shared WAL commit/rollback boundary; restore cursors only after truncate plus fdatasync; fault the namespace if rollback cannot be confirmed; prevalidate allocator installs; refuse writes after a fault and fail closed for native-write paths outside the rollback boundary. Applied to batches, groups, relocation/drop, and clear.
- `test/registered/unit/mem_cache/test_extent_file_backend_unit.py`: replay temporal-order, group/clear, group sync rollback, poisoned namespace, and cross-pool failure regressions.
- `python/sglang/kernels/aot/CMakeLists.txt` and new executable `python/sglang/kernels/aot/build_sm86_gguf.sh`: reproducible SM86 supplemental GGUF `common_ops.so` build/install route, using detected Python includes and a separate `sm86/` output. This remains additive to the pinned wheel.

The explicit RC1→RC2 source delta before this closeout report is five files: 454 insertions, 154 deletions. This report and the M04 control-state updates are also included in the release commit. Existing unrelated M02 edits and untracked work remain unstaged.

## Verification

- Focused Extent suite, final rerun: **142 passed, 1 skipped**; log `/tmp/extent-wal-fix-suite-20261212-r5/pytest.log`.
- `git diff --check`, staged diff check, project-venv `py_compile` of backend/metadata/tests, and `bash -n` of the build script passed.
- SM86 Q4_0/Q6_K finite-scale CUDA dequantization oracle: max absolute error 0.0 for both. Supplemental library SHA256: `c73a394be665bbf5ab22f3ed49bf201d5d4509259976d995a85022fc95016842`.
- KV transfer auxiliary library SHA256: `fe6c5b4238a4228b45d54f36bb5d772d95c0422ea83071050f85f728b66f4e16`; parent and spawned-process operator registration verified.

## Real Full/SWA L3 cold-process restart

Run directory: `/data/sglang-hicache/gemma4-12b/runs/rc2-extent-recovery-20261212T173000Z/`; wrapper status `DONE`; final verdict `restore-verdict.json` has `pass: true`. Prime and restore are separate SGLang processes, same isolated Extent namespace, same fixed prompt SHA256s, frozen M02 model/runtime configuration, Full+SWA, write-through, direct/page-first layout, wait-complete. Both server processes were reaped; ports 31672/31673 free; GPU returned to 1 MiB / 0%.

- 4K input hash `dee6cc54106f8b5e83909eeb42ddddaa0e3a162aaa0593c6976feec1bd7717f9`: post-restart storage source 4,095 tokens; prefetch 4,095; Host→Device load-back 5,118; replay 4,095/4,095; greedy output `[236771]` matched prime.
- 8K input hash `c99e751c1e12b1eb5e42a1ae50d0a1a4ecd7c5935c10836b5730ff824ead8c2e`: storage/prefetch 8,191 tokens; Host→Device load-back 9,213; replay 8,191/8,191; greedy output `[236771]` matched prime.
- Capacity/config recorded in each phase: token capacity Full 1,123,829 and SWA 40,960; actual Host pools 580,369 Full / 21,153 SWA tokens. Backup metrics recorded 12,288 `backuped_tokens_total`, 19,456 backup tokens, and 1,275,224,064 backup bytes.
- Verdict SHA256 `69e54f2413c6333a88a63c4a8130ddecf8e652d69e360ce3f13bea9c4471b4b7`; prime probe `a4693b8778e9c0957f3f085e18d6239a35a269f080f896a097bdd3df00e0b3f4`; restore probe `65818cae843b292f775f35726853fe6aecf872561a0283f8ca978143ad070fe6`.

The restore is a new process/service restart with identical persistent files, not physical-media cold I/O; OS page cache was not dropped. Do not infer power-loss durability from this run.

## RC1 and M06 preserved

RC1 tag object and target are unchanged. The branch base at the start matched `origin/v1.0-3090-gemma4`; M06's six-cell measured results remain as recorded in `control/sglang-1.0-gemma4-12b-l3-final-acceptance/runs/M06-REPORT-20261212.md`. No capacity/performance retuning or six-cell rerun was performed.

## Remaining limitations

- No per-page checksum: arbitrary byte corruption is not detected.
- Physical-media cold I/O and a fresh-prime matched storage-backend pair remain unmeasured; buffered/file-cache observations are not media claims.
- M05 distributed stress remains TP1/PP1; actual OS-level hung `pread` / lost ACK reduction was not injected.
- E052 refs `fe82c69d99` and `a1f4f7c913` unresolved; fixes rely on verified legacy source and local contract tests.
- Native write fast path stays fail-closed until it provides the same rollback guarantees.
