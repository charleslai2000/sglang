# M03 Plan — L2 Host Cache migration

## Current state
M02 accepted by user at finite scope; production L1 configuration frozen. Do not rerun quality, capacity or compute operator checks. M02 report preserves the GGUF quality limitation; do not broaden its claim.

The official v1 tree already has portions of the requested T019.2 behavior: `UnifiedTreeCore.drive_host_eviction` invokes `_reclaim_full_host_duplicates` for write_back Full; `SWAComponent.drive_host_eviction` has a separate SWA host-duplicate path; `UnifiedRadixCache.evict_host` delegates to current tree eviction and drains allocations; `HybridCacheController.allocate_host_transfers` allocates primary/extra pools and rolls back on failure. These are observations from source, not runtime acceptance evidence. Need audit write_through Full duplicates, Full prefix continuity/bottom-up behavior, independent SWA lifecycle, write_back reservation/bounds, and async cancellation/locks before deciding changes.

Historical T019.2 includes useful test/probe recipes and reports a no-L3 Host→Device test, pressure/reclaim, then six paired tier cells. Its observed T019.2 implementation details/results are references, not current v1 acceptance. The historical 12B performance pair reports L1/L2 deltas of +7.1% on C-8 40x20 and +6.0% on long 96x31.3K, but those historical numbers/config/source are not directly transferable.

## Frontier / ordered execution
1. Adapt historical `run-l2.sh`/`l2_probe.py` into this worktree. First run native L1+L2/no-L3 on the frozen L1 settings with a device pool sized below probe working set but without changing production capacity acceptance; assert no storage backend, force L1 demotion and observe true host restore. Record Full/SWA separately and do not use quality scoring.
2. Perform detailed source audit with tests and old r60/r61 references; classify each requested behavior: already native, missing, or structurally inapplicable. Avoid duplicate module/mechanism.
3. For confirmed gaps implement small changes through the named existing call sites; add deterministic unit lifecycle cases, including async cancellation while transfer owns slots/locks. Run focused tests.
4. Run actual L2 correctness/pressure/cancellation probes using L2-only (no L3). Validate Full and SWA transfer bytes, host restore, duplicate copies reclaimed only when not operation-owned/locked, and bounded write_back reservation/backup behavior.
5. Run paired L1 vs L1+L2 cells on the same fixed workload(s), frozen L1 compute settings, context and pool envelope. Report throughput, prefill/decode distinction where available, cache hits and transfer costs; all requests must succeed.
6. Update final M03 report, task/plan/frontier, commit and push. No L3 Extent migration.

## Durable run artifacts
Create task-specific directories under `control/sglang-1.0-gemma4-12b-l1-cache-migration/runs/`; each GPU run records command, identity, start/deadline, actual server configuration, output and cleanup. Do not copy the old checkout's runtime results as local evidence.
