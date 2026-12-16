# T007-H — Native Unified Memory experiment

Status: COMPLETE — ACCEPTANCE FAIL (valid negative experiment)
Work area: `experiments/`

## Objective

Complete the CPU-only native Unified Memory experiment and evidence contract in `goal.md`.

## Inputs

Frozen T007-G baseline/tag, T007-D/F fixture/lifecycle/Oracle/Inspector, official v1.0.0 Unified Memory allocator and the original KV byte budget.

## Completion

Followed `goal.md`; preserved unrelated work; proved the allocator path and byte budget from runtime objects; completed both 800-request conditions; froze and pushed the negative result.

## Result

- Native budget/shared-capacity preflight, E/F two-round Oracle, actual MatchEnd suppression, interval=128 lifecycle, negative preflight guard checks, and the upstream 16-test/33-subtest allocation/reclaim suite passed.
- E/F 800-request runs finished with exact identities and Oracle totals, but failed the requested full-prefix outcome. First E joint miss: send559, round13; first F joint miss: send75, round1. See the evidence review for round tables and direct victim chain.
- Runtime arena plus fixed allocation equals 15,917,293,568 bytes; highest concurrent Full+SWA allocation was 15,911,755,776 bytes. No release/accounting errors were recorded.
- The complete task diff, source call chain, run identities, and raw-evidence hashes are in `/cache/tmp/sglang-1.0/review-code-<commit>.txt` and `review-evidence-<commit>.txt`.
