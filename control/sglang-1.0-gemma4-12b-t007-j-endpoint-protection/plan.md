# Plan — T007-J

Status: COMPLETE (2026-12-17)

## Baseline and limits

Frozen at `041c15e7080a15c8f454229c91590558c8ccb31c` / `t007-i-native-joint-lru-final`; official upstream `168f85b3a1d85935da845cef2dd7fdd777329db1`. Original total budget 15,917,293,568 B, arena 15,911,919,616 B, fixed request table 5,373,952 B. Full/SWA geometry 8,192/163,840 B per token; page 1, SWA window 1,023, chunk 2,048, retirement interval 128, `joint_lru`, MRU suppression off.

## Results

- The online association selected P/D conservatively without reliable history and selected P or D only when the preceding endpoint matched exactly and Full==joint. E/F mechanism chains and a partial shared-prefix fallback passed.
- `touch_prefix` reached Rust `match_prefix_helper_` / `split_node_`. The F coarse D receipt covered 1,278 SWA values (255+1,023); native splitting created the exact `[D-1023,D)` boundary. Prompt and Finished windows each covered 1,023 values; initial dual-window unique union was 1,278. Full owner IDs and live SWA mappings were unchanged across splitting.
- Receipt handoff, shared ancestry, release/reacquire, and cleanup passed. Protected Full/SWA counts returned to zero and allocator byte-accounting errors were absent.
- E and F each completed 120/120 frozen requests with exact prompt hashes and identity. Every request had Full hit == joint hit == independent Oracle. First native joint reclaim occurred at send72 in both cells; no Oracle mismatch occurred. E totals: Oracle/Full/joint 133,127, joint/input 48.15%. F: 153,527, joint/input 55.53%. Each achieved 100% joint/Oracle.
- At send72 E selected an unlocked Full leaf and cascade removed its 255 Full/SWA values; the tested windows remained reusable. F selected an SWA-only value outside the protected D interval while its Full node remained locked. Thus old unprotected values became reclaimable under native joint_lru.
- Every checked live tree reference had a current owner-derived SWA read mapping; zero actual read-map failures and zero unpairable references. Stored tree row markers differed from current mappings (E 10,985, F 24,567 marker differences), so marker equality is not a valid mapping check. No incorrect hit was observed.

## Limits and conclusion

The CPU arena was backed by a fresh sparse temporary-file mmap to preserve the exact native arena size and zero-initialized semantics without materializing 15.9 GB of resident memory. Native KVArena, ChainAllocator, UnifiedRadixCache, geometry, budget, and eviction were unchanged. Fixture outputs are deterministic synthetic histories, not model-generated output. E/F evidence covers only the first 3 rounds (120 requests per condition); it does not establish 20-round success, concurrent Scheduler behavior, GPU behavior, production safety, or production GO. Upstream APIs sufficed for this CPU mechanism experiment.

Review materials: `/cache/tmp/sglang-1.0/review-code-<commit>.txt` and `review-evidence-<commit>.txt`.
