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
- [x] Exact two-round oracle and prompt-only release preservation/freeing assertions pass.
- [ ] Per-round Full/joint reuse, separate same-client/cross-client oracle counts, eviction/shortfall, and first-failure evidence are recorded.
- [ ] Generated retained branches, temporary decode allocations, and historical SWA-window loss are distinguished.
- [ ] One Markdown under `/data/tmp/T007/` contains results, R1-relative full diff, commit/tag, and remote status.

## Result
The CPU driver correctness suite passes 6 tests. The release semantic gate directly observed the prompt values retained, 255 decode-owned tokens released, no Full-trie prefix beyond the prompt, and lock/request-row return. Fixed-history Oracle is the prior prompt because the simulated output diverges from the fixture's next prompt; continuous-history Oracle is prior prompt + 255 forwarded fixture outputs. The completed C/D traces were hash-reconciled and only their Oracle labels/rates were recomputed; the original overgeneralized-Oracle JSON is preserved as superseded evidence. B completed 800 requests: continuous Oracle union 9,727,247, Full/joint hits 9,533,447/16, Full/SWA evictions 202,980/5,948,628, first SWA shortfall send32. At client0's send40 mismatch, its release-time 255-token generated node was gone; prompt Full values remained but SWA prompt continuity had fallen to one token. One-token SWA decode shortfalls co-evicted 255 Full and 255 SWA values without Full shortfall. C/D have identical cache results; prompt-only release leaves no generated branch to distinguish their fixed/continuous histories.

## Remaining
- Finish and audit B/C/D matrix artifacts, first mismatch and capacity/occupancy classification.
- Build the single report, commit/push final candidate, create independent annotated tag, and verify remote refs.
