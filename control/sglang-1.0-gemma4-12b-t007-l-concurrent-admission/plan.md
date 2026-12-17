# Plan — T007-L

Status: ACTIVE

## Frozen contract

Inherit T007-K unchanged: original 15,917,293,568 B budget, 15,911,919,616 B arena, FP8 Full/SWA geometry, native Unified Memory + joint_lru, page 1, SWA window 1023, retirement 128, Rust Inspector, fixture and Oracle. No production implementation or strategy changes.

## Current frontier

1. Reuse K runner and upstream `PrefillAdder`/`ChainPrefillBudget`; build a deterministic CPU controller that schedules admitted requests together, splits prefill into native 2048-token batches, interleaves decode and keeps Req locks/ownership live until finish.
2. First close a small lifecycle loop. Only then rebuild frozen sends 0–759 and execute sends 760–799 under a 40-entry saturated waiting queue and upstream 32-running admission ceiling.

Target calls read: Scheduler `_get_new_batch_prefill_raw`/`update_running_batch`; `PrefillAdder.add_one_req`/`add_chunked_req`/`_commit_prefill_admission`; `ChainPrefillBudget`; allocator `admits`/`ensure_capacity`; D/K checkpoint, release, retirement and endpoint handoff.
