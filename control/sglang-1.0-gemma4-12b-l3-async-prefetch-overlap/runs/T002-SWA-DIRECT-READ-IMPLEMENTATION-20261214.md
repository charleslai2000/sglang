# T002 — Extent SWA direct-read checkpoint (2026-12-14)

> Historical checkpoint retained for provenance. The final CPU-buffer guard, production pointer audit, six-pair serving results, timing attribution and acceptance conclusion are in `T002-FINAL-EVIDENCE-20261214.md` and supersede the WIP/untested statements below.

## Delivered prototype
Default-off opt-in `SGLANG_HICACHE_EXTENT_DIRECT_SWA_READ` is on origin branch at commits `4157ca7c599ea176af182c19a5a3a4ea60560218` and `2f2f3b2a830278607745302c27b15923098c3b69`. Direct path is limited to SWA `MHATokenToKVPoolHost`, page size 1, page-first/page-first-direct layouts with valid metadata, disjoint pointers in K/V arenas, and non-overlapping storage refs; otherwise existing staging path is used. The final commit adds a shared host-layout domain lease, held across synchronous preadv, and both commits are pushed. No new release tag was created; T001 tags remain unchanged.

## Regression and safety
With the local SM86 overlay, full backend file passed after the final commit: **150 passed, 1 skipped** (`/tmp/t002-verify-20261214/pytest.log`, SHA-256 `d0e57b81d7804d6acae8209350f287a7e0b3c4178335526eccdc4e6d26196dcd`). Tests exercise exact-byte restore, default-off legacy path, short-read miss, generation invalidation during IO, overlapping refs fallback, and a real MHA page-size-2 fallback. Scoped `git diff --check` and Python `compileall` passed.

The worker call path is synchronous: `CacheController.prefetch_io_aux_func` runs `_page_transfer`, which invokes `batch_get_v2` directly, and only after it returns does the worker set `operation.io_finished` and publish the final ACK. Thus the preadv completes before worker operation retirement. The direct path holds the shared layout-domain lease over metadata validation and the synchronous reads. (Ordinary non-shared MHA pools return no layout domains.) Cancellation is checked in `_page_transfer` before issuing a batch; if cancellation happens after a synchronous read starts, the storage call finishes under lease and the normal ACK/retirement path remains. No cancellation-specific direct-path test was added; no async IO or independent publication was introduced.

## Production geometry audit
The frozen fixture server log/config identifies Gemma4 SWA as FP8 E5M2, `page_size=1`, `page_first_direct`, 40 sliding-attention layers, and MHA SWA Host Pool. The runtime log records 12,288 SWA device tokens and actual allocated Full/SWA host pool capacities (32,769/24,577 tokens in the matched arm). Gemma4 config has 40 sliding layers among 48. A CPU-backed MHA construction with the same 40-layer, 8-head, 256-dim FP8 geometry produced a 176,128-byte page, consistent with `40 * 8 * 256 * 2 K/V bytes`. This verifies static/config geometry and a constructed buffer, not the actual GPU process's pointer metadata. The production fixture is therefore not yet fully certified for pointer/lifetime applicability.

## Local timing signal (CPU-backed, buffered page cache)
Repro scripts and raw stdout retained at `/tmp/t002_swa_microbench.py`, `/tmp/t002_swa_prod_microbench.py`, and conversation/tool output; a concise outcome record is `/tmp/t002-benchmark-results.txt`. Four-page paired batches, alternating order:
- Small 64-byte synthetic pages: staging median about 277.6 us vs direct 112.2 us across seven 300-request blocks.
- Gemma4-shaped 176,128-byte pages: staging medians about 15.08–15.11 ms vs direct 0.183–0.358 ms across nine 400-request blocks.

This is a positive backend-local signal, largely avoiding per-page dummy allocation/copy/scatter, with warm OS page cache and CPU-addressable tensors. It is **not** a serving latency measurement or physical-media IO measurement. No GPU Host Pool experiment, Full-read matched timing, isolated copy timing, or Extent index-lock-wait instrumentation was captured. Consequently, it is not sufficient to run the fixed 4K/8K serving fixture under the gate set for T002; no T002 fixture run was made.

## Review artifact and limitations
The exact production code/test diff against T001 baseline is `control/sglang-1.0-gemma4-12b-l3-async-prefetch-overlap/runs/T002-SWA-DIRECT-READ.diff` (501 lines, 21,529 bytes), SHA-256 `009cb31186c8ccf42249e569761cb6dd385bd350c9f34c3387d27af5e29d5774`; this file is solely the diff of the three owned files and excludes the unrelated dirty worktree. The fixed input fixture identity remains SHA-256 `5fbe90d3dd2757b14831b27e43afaaa22424056c3027ca9e069b5b037c5d13ba`.

The feature remains default-off. No default enablement, T002 release tag, or serving fixture validation is claimed. T001 remains sealed COMPLETE WITH LIMITATIONS; its hidden-wait, causal-benefit, and trace-perturbation conclusions are unchanged and unverified. Worktree has unrelated dirty/untracked artifacts preserved.
