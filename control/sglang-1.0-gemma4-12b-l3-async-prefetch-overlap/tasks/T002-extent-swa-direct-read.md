# T002 — Extent L3 SWA direct-read optimization

Status: DONE (2026-12-14)

## Work area
`/home/ubuntu/workspaces/3rdparty/sglang-1.0`; evidence/report under `/data/tmp/` and `runs/`.

## Objective
Evaluate whether Extent SWA v2 reads can use `preadv` directly into compatible MHA SWA Host Pool buffers, avoiding the existing per-page staging/scatter path, without changing storage format, WAL, GC, scheduling, ownership or Rust TreeCore. Establish correctness first and require measured benefit before enabling in any deployment. Keep the feature default-off absent evidence.

## Inputs
- Fixed T001 baseline: `7d94a09f3509c5400a32fd220ec0f263506c2414`, branch `v1.0-3090-gemma4`; do not reopen T001.
- `research/l3-swa-direct-read-feasibility-20261214.md`.
- Existing fixed 4K/8K fixture is only eligible after local gain is demonstrated; no M06/M06-like matrix expansion.

## Completion
- Audit actual SWA Host Pool geometry, metadata, memory lifetime, and eligibility; preserve safe fallback.
- Test byte equivalence, short reads, invalid/ref-reuse handling, duplicate/overlapping refs, unsupported layouts and existing Full/Mamba paths.
- Obtain paired local timings for Full reads, SWA reads, SWA staging copy, and Extent index-lock wait; only then decide whether to use the fixed fixture.
- Preserve artifacts/report, update this task/plan/frontier, and stage only T002-owned reviewed files. No default enablement without demonstrated gain.

## Result
Completed with strong positive serving evidence; **recommend default-on for compatible Gemma4 Extent SWA Host Pools**, while the committed default remains `EnvBool(False)` (the option was explicitly enabled only for B).

- Implementation is in `extent_file_backend.py`/`environ.py`, guarded to named MHA SWA pools with page size 1, `page_first`/`page_first_direct`, CPU-contiguous arenas, validated disjoint metadata, non-overlapping refs, generation verification, short-read miss handling, and staging fallback. Commit `846e29d2c6d77064e248be586574671d47d8cd07` adds the CPU-contiguous guard/test on top of `2f2f3b2a830278607745302c27b15923098c3b69` and `4157ca7c599ea176af182c19a5a3a4ea60560218`; fixed annotated tag `t002-swa-direct-read-final-20261214` points to that code commit.
- Full Extent backend suite after final commit: **151 passed, 1 skipped** (log `/tmp/t002-pytest-final.log`). Includes the existing flat-page byte oracle, direct default-off path, short reads, generation invalidation, overlapping refs fallback, non-CPU buffer rejection, and real MHA page-size-2 fallback.
- Production process audit: `MHATokenToKVPoolHost`, FP8 E5M2 device KV, page size 1, `page_first_direct`, CPU contiguous/pinned uint8 backing, 163,840 B/token, disjoint K/V ranges with 81,920-byte pages/stride. A/B exact fixed-store recovery: 4K/8K L3 source 4,095/8,191 tokens (`device=0,host=0`), oracle outputs `[874]`/`[818]`; **2,046/2,046 SWA page hashes identical**, B 2/2 direct calls and 1,023/1,023 pages per length true.
- Six alternating-order fixed-fixture pairs (3 per length; 12 cells, target-only 1,024-token generation): all exact L3 source, oracle match, and identical A/B output hashes; B direct dispatch true every cell. 4K TTFT paired B−A **−1.1403 s** (SD 0.0260, −65.9%); 8K **−1.2088 s** (SD 0.0347, −62.7%). TPOT unchanged within noise (4K +0.0996 ms SD 0.1675, 8K +0.0011 ms SD 0.0027). Exported `storage_prefetch_wait` −1.1383 s/−1.1952 s; `prefill_latency` unchanged.
- Full/SWA Extent read requested bytes match A/B (4K Full 33,546,240 B, 8K Full 67,100,672 B, SWA 167,608,320 B per cell). Temporary run-local timing attribution (separate TIME-A/B, not production observability): staging A spent **2,937.18 ms** after SWA reads (dummy alloc 1.40, scatter 1,827.22, dummy copy/loop 1,108.56 ms); B removed it (SWA direct total 131.97 ms). Full v1 reads unchanged; Extent index-lock wait negligible (0.208 ms A / 0.238 ms B total).
- Evidence bundle: `runs/T002-FINAL-EVIDENCE-20261214.md`; `/data/tmp/l3-async-prefetch-overlap-20261212/t002-serving-ab-20261214T200000Z/` (`final/T002-FINAL-REPORT.md`, `AUDIT-CORRECTNESS-SUMMARY.json`, `arms/performance/summary.json`, `arms/timing/timing-summary.json`). Review diff `runs/T002-SWA-DIRECT-READ.diff` SHA-256 `4b6a5bcc372034bb82aa42124b22ed22ffbbf3d78982af7975e35c958f96781d`.

## Remaining
- None for T002 evaluation. Default-enable decision is left to deployment configuration; limitations: buffered local reads (not physical-media I/O), audited Gemma4 geometry only, and T001 hidden-wait/causal-overlap conclusions remain unverified.
