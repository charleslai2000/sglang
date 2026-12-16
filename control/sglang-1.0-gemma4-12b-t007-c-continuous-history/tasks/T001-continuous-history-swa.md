# T001 — Continuous history and SWA retention value

Status: DONE
Work area: experiments

## Objective
Determine how continuous generated history and prompt-only finished release change joint Full/SWA reuse at production capacities.

## Inputs
- User objective in the active thread.
- Baseline `39d416635dd8e7de66c4e0193cf0b563aa3b3860` and frozen T007-B-R1 artifacts.
- R1 CPU driver and `release_kv_cache` / UnifiedRadixCache production semantics.

## Completion
- [x] Reuse R1 D as A and run B/C/D with identical 800 prompt hashes and send order.
- [x] Exact two-round oracle and prompt-only release preservation/freeing assertions pass.
- [x] Per-round Full/joint reuse, separate same-client/cross-client oracle counts, eviction/shortfall, and first-failure evidence are recorded.
- [x] Generated retained branches, temporary decode allocations, and historical SWA-window loss are distinguished.
- [x] One Markdown under `/data/tmp/T007/` contains results, R1-relative full diff, commit/tag, and remote status.

## Result
The final 6-test CPU correctness suite passed. Release semantics retained the published prompt, freed all 255 request-owned decode slots, returned the lock/request row, and exposed no Full prefix beyond the prompt. Fixed-history Oracle union is 9,533,447 and continuous-history Oracle union is 9,727,247; cross-client candidate counts are separately reported and not added to same-client prefixes. A/B native finish yielded Full/joint 9,533,447/16; C/D prompt-only yielded 8,763,651/30. Full/SWA reclaim was 202,980/5,948,628 for A/B and 806,624/5,349,232 for C/D. The report includes all per-round counts/rates, capacity events, first mismatch Inspector states, the superseded-oracle correction history, limits, R1-relative full diff, commit/tag, and remote verification at `/data/tmp/T007/T007-C-FINAL.md`.

## Remaining
- None.
