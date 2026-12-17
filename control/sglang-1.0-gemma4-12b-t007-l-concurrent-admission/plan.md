# Plan — T007-L

Status: COMPLETE

## Frozen contract

Inherit T007-K unchanged: original 15,917,293,568 B budget, 15,911,919,616 B arena, FP8 Full/SWA geometry, native Unified Memory + joint_lru, page 1, SWA window 1023, retirement 128, Rust Inspector, fixture and Oracle. No production implementation or strategy changes.

## Completed

1. Reused K runner and upstream `PrefillAdder`/`ChainPrefillBudget`; actual CPU execution admitted concurrent requests, chunked prefill at 2048, interleaved decode, and held Req ownership through finish.
2. Closed the small lifecycle smoke, then independently rebuilt E/F sends 0–759 and executed sends 760–799 from a saturated waiting queue with upstream `max_running_requests=32`.

Target calls read: Scheduler `_get_new_batch_prefill_raw`/`update_running_batch`; `PrefillAdder.add_one_req`/`add_chunked_req`/`_commit_prefill_admission`; `ChainPrefillBudget`; allocator `admits`/`ensure_capacity`; D/K checkpoint, release, retirement and endpoint handoff.

Actual call path and evidence are recorded in the two review files. Three E and five F native Decode retractions released request-owned state and restored decode fit; all requests eventually completed. This CPU harness does not execute model forward, GPU work, real Poisson arrival timing, or service scheduling.
