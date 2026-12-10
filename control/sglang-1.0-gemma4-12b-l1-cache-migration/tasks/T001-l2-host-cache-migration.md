# M03 T001 — L2 Host Cache migration

Status: ACTIVE — implementation integrated; native/runtime acceptance incomplete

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
- [x] Run and preserve an L1+L2/no-L3 service recovery baseline before code changes.
- [x] Record active-v1 behavior gaps; the serving implementation is Rust `RustUnifiedTreeCore`, not Python fallback.
- [x] Add narrow write-through Full reclaim, preserving prefix closure, plus Python and Rust focused regression tests.
- [ ] Execute the new native Rust test in a compatible build; current venv PyTorch 2.14.1 is incompatible with tch 0.24/PyTorch 2.11. Final Python `CustomTestCase` file now passes all five tests.
- [x] Verify no-L3 Full/SWA Host restoration and exact scored data/output correctness; run-level transfer volumes recorded.
- [ ] Demonstrate ON/OFF reclaim under valid Host pressure with observed Full duplicate release; current valid cells show identical counters and the larger cell is rejected by SWA Host capacity guard.
- [ ] Complete write_back reserve/bounds and async cancellation/ownership lifecycle audit and tests.
- [ ] Complete L1 and L1+L2 fixed-workload performance runs; gated on valid pressure/reclaim correctness evidence.
- [ ] Update plan/frontier, commit and push task-owned work; preserve unrelated changes.

## Result
After correcting Host ratio and using diagnostic pools, two no-L3 telemetry runs with identical configurations establish real recovery: first post-pressure target match was 4,095 Host + 1 Device; 64 input-logprob/top-5 positions and greedy output matched exactly. Per-pool run-level D2H/H2D counts and bytes are in `runs/l2-reclaim-ab-20261210.md`. They are not reclaim-effect evidence: ON/OFF counters are identical, four fillers fit within Host capacity, passive residency endpoint is unavailable, and no reclaim-specific count exists. An eight-filler run (36,873 tokens) was rejected before probe because SWA Host capacity is 24,577; no requests sent. Reports and artifacts are under `runs/l2-reclaim-{on,off}-...` and `runs/l2-reclaim-on-pressure-...`.

Native Full duplicate reclaim now runs for write-through and write-back, with write-through child-host guard and repeated bottom-up passes to retain Host prefix closure. Pending/settled/load-back/host-lock checks, CacheAction release, Full-only freeing, and independent SWA lifetime remain. Implementation was pushed at `102c974c7f`; follow-up comment clarification at `6bb6a4e639`. Rust regression covers bottom-up prefix-closed reclaim, but native test execution is blocked by local tch/PyTorch mismatch; do not claim it passed. Five Python fallback test functions passed by direct invocation before conversion to `CustomTestCase`; rerun final test file. Detailed evidence and limits: `runs/l2-reclaim-ab-20261210.md`.

## Remaining
Next: obtain a capacity-bounded workload that produces actual Full Host pressure without exceeding the independent SWA Host pool, and expose a safe non-mutating residency or reclaim-specific observation before interpreting ON/OFF differences. Final Python `CustomTestCase` tests passed (5/5); execute the Rust regression in a compatible native extension build path; complete write_back reservation/backup bounds and async cancel/ownership checks. Only then run matched L1 vs L1+L2 performance. L3 remains out of scope.
