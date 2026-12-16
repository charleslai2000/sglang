# T001 — Continuous history and SWA retention value

Status: ACTIVE
Work area: experiments

## Objective
Determine how continuous generated history and prompt-only finished release change joint Full/SWA reuse at production capacities.

## Inputs
- User objective in the active thread.
- Baseline `39d416635dd8e7de66c4e0193cf0b563aa3b3860` and frozen T007-B-R1 artifacts.
- R1 CPU driver and `release_kv_cache` / UnifiedRadixCache production semantics.

## Completion
- [ ] Reuse R1 D as A and run B/C/D with identical 800 prompt hashes and send order.
- [ ] Exact two-round oracle and prompt-only release preservation/freeing assertions pass.
- [ ] Per-round Full/joint reuse, separate same-client/cross-client oracle counts, eviction/shortfall, and first-failure evidence are recorded.
- [ ] Generated retained branches, temporary decode allocations, and historical SWA-window loss are distinguished.
- [ ] One Markdown under `/data/tmp/T007/` contains results, R1-relative full diff, commit/tag, and remote status.
