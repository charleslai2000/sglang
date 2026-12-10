# M03 T001 — L2 Host Cache migration

Status: ACTIVE

## Work area
Worktree `/home/ubuntu/workspaces/3rdparty/sglang-1.0`, branch `v1.0-3090-gemma4`. Historical `sglang-hicache` tree is read-only.

## Objective
Starting from the frozen M02 Gemma4 production L1 configuration, run the v1-native L1+L2/no-L3 route to establish the real restore baseline. Audit current UnifiedRadixCache/UnifiedTreeCore/HybridCacheController against old r60/r61 and accepted T019.2. Implement narrowly only missing host-cache behavior: duplicate reclaim, Full prefix-chain ordering, independent SWA host copies, write_back reservation and bounded transfer/recovery, and async cancellation/ownership. Reuse lifecycle tests and T019 fixtures. Demonstrate real L2 recovery/data correctness, capacity/duplicate pressure and concurrency cancellation, then matched L1 vs L1+L2 performance.

## Inputs
- `../goal.md`; M02 frozen recipe and acceptance caveat at `../sglang-1.0-gemma4-12b-l1-migration/runs/M02-CLOSEOUT-20261209.md`.
- Read-only historical evidence: `../sglang-hicache/control/gemma4-12b-qat-gguf-compact/runs/T019.2-HYBRID-RESIDENCY.md`, `T019.1-L1-CACHE-REUSE.md`, and `runs/t0192/{run-l2.sh,l2_probe.py,run-tier-cells.sh,analyze_tier_cells.py,analyze_tier_counters.py}`. Port no source from sibling tree.
- Required extension points: `python/sglang/srt/mem_cache/unified_cache/unified_tree_core.py`, `components/full.py`, `components/swa.py`, `python/sglang/srt/mem_cache/unified_radix_cache.py`, `python/sglang/srt/mem_cache/hybrid_cache/hybrid_cache_controller.py`.
- GPU serialization lock `/tmp/f1-r16b-gpu-exclusive.lock`.

## Completion
- [ ] Run and preserve an L1+L2/no-L3 service recovery baseline before code changes.
- [ ] Record upstream mechanisms and exact behavior gaps against historical T019.2/r60/r61.
- [ ] Add narrow fixes and focused lifecycle/unit tests only for verified missing semantics.
- [ ] Verify real L2 Full/SWA restoration, bytes/coverage and failure/cancel cleanup; test pressure, duplicate reclaim, write_back bounds and async locks/resource ownership.
- [ ] Complete L1 and L1+L2 fixed-workload performance runs with no failed requests and immutable compute settings.
- [ ] Write final report, update plan/frontier, commit and push task-owned work; preserve unrelated changes.

## Result
First real L1+L2/no-L3 probe completed on 2026-12-10 and failed the restored-prefix correctness comparison: Full pool 65,536, SWA 40,960; target 10,306, four fillers × 16,384, total working set 75,842. Service `server_info` confirmed `hicache_storage_backend=null`, write_through, FP8 E5M2. After pressure, target cached count returned to 10,306, but 63/64 continuation logprobs differed from device reference (max 3.49261754 nats), top-5 and greedy also differed; immediate repeat was identically wrong. See `runs/baseline-assessment-20261210.md` and raw `runs/l2-baseline-20261210T053000Z/l2.json`. This resembles historical T019.2's one-token restore-boundary symptom but does not yet prove identical root cause. No cache source edits yet.

Source audit confirmed several historical mechanisms are absent from this HEAD: write_through Full duplicate reclaim with prefix closure, demand-driven subtree passes (current implementation walks only two candidate passes without host-subtree leaf rule), floor-aware write_back shortfall/reclaim retry, ACK redrain, and operation-owned async anchor pins. SWA host eviction/LRU, Full duplicate tracking for write_back, host lock/pending transfer barriers, and atomic pool allocation rollback are present. Exact migration remains gated on diagnosing the active restore defect and running focused tests.

## Remaining
Investigate current restore boundary correctness first; implement narrow fixes plus lifecycle tests based on direct evidence. Then repeat true L2 Full/SWA recovery, capacity/duplicate pressure, async cancel/ownership, and only after correctness passes run matched performance. L3 remains explicitly out of scope. WIP commits `c702f48d1d` and `ff87daea71` are pushed on the task branch.
