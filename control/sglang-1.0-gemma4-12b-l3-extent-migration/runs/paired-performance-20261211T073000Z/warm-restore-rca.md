# Extent warm-restore RCA — committed-group invalidation on slot reclaim

Run: `runs/paired-performance-20261211T073000Z/`
Fixed source: `python/sglang/srt/mem_cache/storage/extent/extent_metadata.py`
Verification fixture: `runs/extent-warm-replay-20261211T100800Z/`

## Symptom

After the paired Extent prime and a process restart, the fixed 4K prompt returned `cached_tokens=1`; the scheduler emitted one `storage_prefetch_hit_tokens_total`, zero `prefetched_tokens_total`, zero `load_back_tokens_total`, and `storage_prefetch_unfulfilled_tokens_total{reason="below_threshold"}=1`. The client hit its 180 s restore poll. The same server restored the independently seeded 8K prompt completely. The failure was therefore a namespace/replay state defect specific to the 4K page set, not a transfer or backend failure.

## Exact pre-query state

The manifest checkpoint was LSN 271, generation 1, 17,802 entries, 125 slots. Active WAL frames 272–467. At LSN 271 the 4K Full ranges were `[0–1024]` and `[2048–4095]` (3,073 keys; gap 1025–2047); the 8K Full prefix was complete.

The relevant WAL history:

| seq | frame | effect |
|---|---|---|
| 320 | `GROUP_COMMIT` | group 4, 2,046 members: 1,086 Full in slot 2, 387 SWA in slot 1, remainder elsewhere. Publishes the complete 4K Full+SWA set. |
| 361 | `BATCH_COMMIT` 42 | watermark reclaim relocates 389 live refs (388 component 2/SWA, 1 component 0/Full) from slot 1 to slots 26/27. |
| 363 | `DROP_SLOT` 1 | releases slot 1, bumps generation to 2. |
| 424 | later commit | the failed warm request re-prefills and re-backs-up 4,096 tokens, restoring apparent completeness. |

Thus the last state the warm server *should* have seen is the LSN-271 checkpoint plus the WAL through seq 363 (before its own request): complete 4K Full+SWA after the group commit and relocation, with slot 1 dropped.

## Root cause

`replay_records` treated a committed group as valid only while every member's slot survived. On `DROP_SLOT`, it set `group_states[group] = None` for every group that had a member in the dropped slot. Group 4 spanned slots, so dropping slot 1 invalidated the *entire* group — including the 1,086 Full members in slot 2 and all other surviving members. The replay removed 1,023 contiguous Full pages `[1025..2047]` and 578 SWA pages, leaving a 3,073-key Full set with a 1,023-page hole and an incomplete SWA window. The unified lookup folded Full and SWA hits to one page, which the prefetch threshold then declined.

The relocation at seq 361 shows why this is wrong: the cache had already copied 389 live refs out of the victim slot before `DROP_SLOT`. Only entries whose `extent_id` is the dropped slot are actually gone. Group atomicity is a *publish* property at first commit, not a lifetime property of every member.

A second latent ordering defect was found in the same fold: `complete_entries` was built by iterating `group_complete`, so a committed group entry installed at `GROUP_COMMIT` could override a later ungrouped rewrite of the same key (single-key `set`, reclaim relocation). Install order must follow WAL commit order.

## Fix

In `extent_metadata.py`:

- Track group membership as written (`group_states[group] = [entry, ...]`) and the group's commit sequence.
- On `DROP_SLOT`, filter each affected group to `surviving = [e for e in members if e.extent_id != decoded.slot]`; keep the group if any member survives, discard it from `group_complete` only when empty.
- Record `batch_commit_seq` for `FRAME_BATCH_COMMIT` and `group_commit_seq` for `FRAME_GROUP_COMMIT`.
- Build `complete_entries` as `(install_seq, ManifestEntry)` values and sort by install sequence before the final fold. A later ungrouped `set`/relocation now wins over an earlier group commit.

No per-extent or backend behavior changed; the format and WAL frames are unchanged. This is replay-only.

## Offline verification against the preserved WAL

The preserved WAL was replayed read-only at intermediate and final LSNs:

| state | old replay 4K | fixed replay 4K | fixed replay 8K |
|---|---|---|---|
| seq 405 (pre-warm-request) | Full prefix 1,025; `[1025..2047]` gone; 578 SWA gone | `kv_hit_pages=4096`, SWA 4096 | 8,192 / 8,192 |
| final seq 467 | complete only because the failed request rewrote the pages | 4,096 / 4,096 | 8,192 / 8,192 |

Complete committed groups rose from 14 (old) to 15 (new) because the partially surviving group is now retained. The final WAL's apparent completeness is *not* evidence that the warm server saw a complete prefix; it is an artifact of the failed request's re-prefill.

## End-to-end verification

A sparse copy of the mutated namespace was made and only the copied manifest's `data_dev`/`data_ino` were repaired to the copy's inode. The source namespace hashes were recorded before and after and are unchanged.

`runs/extent-warm-replay-20261211T100800Z/replay-verdict.json`:

- Preflight replay: manifest LSN 271, generation 1, 19,458 entries, 15 complete groups; 4K `kv_hit_pages=4096`/SWA 4096; 8K 8192/8192.
- Fresh service on the copy: 4K restored 4,095 tokens, 8K restored 8,191; storage-prefetch and Host-prefetch observed; Host→Device load-back 5,118/9,213 tokens; greedy output `[236771]` for both.
- Replay TTFT 0.1304 s (4K) and 0.1300 s (8K), descriptive only.
- Tracer: 3,434 `data_file.preadv` calls, 499,441,664 B requested/returned; 395 `pwritev`, 64,094,208 B. Storage-prefetch metrics for the trigger were 4,095/8,191. These are buffered-FS / page-cache observations, not physical-media I/O.
- Clean stop: port free, no processes, GPU 1 MiB/0%, lock free, source hashes unchanged.

## Tests

Added to `test/registered/unit/mem_cache/test_extent_file_backend_unit.py`:

1. `test_replay_reclaim_preserves_surviving_member_of_committed_group` — committed Full+SWA group, then reclaim drops the Full slot; SWA must survive reopen. Fails pre-fix.
2. `test_ungrouped_rewrite_after_group_commit_wins_on_replay` — grouped write, later ungrouped rewrite; reopen must return the later bytes. Fails without commit-sequence sorting.
3. `test_real_process_crash_recovery_honors_group_commit` — a child writes a group and exits via `os._exit(0)` without close/atexit/checkpoint; uncommitted groups stay invisible and a committed sibling survives with its bytes.
4. `test_short_aggregate_read_returns_cache_miss` — short `_pread_full` read returns `None` while `exists()` stays true.
5. `test_v1_short_vectored_read_marks_pages_as_misses` — short `_preadv_full` read marks the batch miss.

Full suite: **139 passed, 1 skipped**. Dependent suites passed: grouped-backup controller 9, backup settlement 7, write-back ordering 2, unified HiCache regressions 8, storage format tag 6.

## Residual limitations

- No per-page checksum: arbitrary byte corruption is undetectable; only short/missing reads become misses.
- The original paired run's warm phase remains a failed experiment; the fixture is the corrective replay evidence. It used a copy of the same mutated namespace, not a fresh qualification.
- All restore I/O figures are buffered-FS/page-cache observations. Physical-media coldness and a matched fresh-prime I/O comparison were not established by this run.
- `recency_order` checkpoint indexes are applied to the post-replay entry list; LRU recency after replay may not exactly match the pre-crash order. This affects eviction choice, not hit correctness, and was not changed.
