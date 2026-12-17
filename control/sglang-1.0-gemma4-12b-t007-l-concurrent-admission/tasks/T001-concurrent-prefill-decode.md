# T001 — Native concurrent prefill and decode pressure

Status: COMPLETE
Work area: `experiments/`

## Objective

Validate frozen K endpoint locks and prefix reuse with native upstream concurrent admission, chunked prefill and overlapping decode under CPU-only controlled execution.

## Inputs

T007-K final Runner/fixture/Oracle, native Rust inspector and sparse KVArena; upstream Scheduler, PrefillAdder, ChainPrefillBudget, ChainAllocator, Req checkpoint/release and window retirement.

## Completion

Pass a small real concurrent lifecycle closure before running E/F sends 760–799. Preserve prior cache protection by replaying sends 0–759 only if no restorable native snapshot exists. Record exact matches, admissions/defer reasons, active and batch counts, chunk/decode progress, capacity, reclaims, ownership, protection and cleanup. Publish concise code/evidence reviews and freeze/tag.

## Result

Small native closure passed on CPU: two Req lifecycles overlapped; PrefillAdder formed batch sizes 1 and 2, continued a long input through 2048-token chunks, and one new prefill ran while an existing request decoded. Both requests completed; request rows, endpoint protection, allocator accounting, and current owner mappings returned clean.

Formal last-round results: E/F each completed 40/40 requests with every first-business match equal to the independent Oracle in Full and joint. Active peak was 6. Native Decode retractions: 3 E / 5 F, all restored fit and requeued work progressed. Final-round joint victim counts: 142 E / 180 F. Arena plus sink peak equaled the 15,911,919,616 B arena in both cells. All request rows and endpoint-protection state were returned with no allocator or mapping-owner errors. Full detailed counts and raw evidence hashes are in `/cache/tmp/sglang-1.0/review-evidence-<final-commit>.txt`.

## Remaining

Complete; see the final review files and tagged commit.
