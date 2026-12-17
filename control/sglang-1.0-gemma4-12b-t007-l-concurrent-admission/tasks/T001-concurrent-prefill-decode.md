# T001 — Native concurrent prefill and decode pressure

Status: ACTIVE
Work area: `experiments/`

## Objective

Validate frozen K endpoint locks and prefix reuse with native upstream concurrent admission, chunked prefill and overlapping decode under CPU-only controlled execution.

## Inputs

T007-K final Runner/fixture/Oracle, native Rust inspector and sparse KVArena; upstream Scheduler, PrefillAdder, ChainPrefillBudget, ChainAllocator, Req checkpoint/release and window retirement.

## Completion

Pass a small real concurrent lifecycle closure before running E/F sends 760–799. Preserve prior cache protection by replaying sends 0–759 only if no restorable native snapshot exists. Record exact matches, admissions/defer reasons, active and batch counts, chunk/decode progress, capacity, reclaims, ownership, protection and cleanup. Publish concise code/evidence reviews and freeze/tag.

## Result

Not started.

## Remaining

Implement and verify the small closure; then perform the authorized final-round E/F pressure run if the closure passes.
