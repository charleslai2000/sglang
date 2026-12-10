# M03 Plan — L2 Host Cache migration

## Current state
M02 accepted by user at finite scope; production L1 configuration frozen. Do not rerun quality, capacity or compute operator checks. M02 report preserves the GGUF quality limitation; do not broaden its claim.

The official v1 tree already has portions of the requested T019.2 behavior: `UnifiedTreeCore.drive_host_eviction` invokes `_reclaim_full_host_duplicates` for write_back Full; `SWAComponent.drive_host_eviction` has a separate SWA host-duplicate path; `UnifiedRadixCache.evict_host` delegates to current tree eviction and drains allocations; `HybridCacheController.allocate_host_transfers` allocates primary/extra pools and rolls back on failure. These are observations from source, not runtime acceptance evidence. Need audit write_through Full duplicates, Full prefix continuity/bottom-up behavior, independent SWA lifecycle, write_back reservation/bounds, and async cancellation/locks before deciding changes.

Historical T019.2 includes useful test/probe recipes and reports a no-L3 Host→Device test, pressure/reclaim, then six paired tier cells. Its observed T019.2 implementation details/results are references, not current v1 acceptance. The historical 12B performance pair reports L1/L2 deltas of +7.1% on C-8 40x20 and +6.0% on long 96x31.3K, but those historical numbers/config/source are not directly transferable.

## Frontier / ordered execution
1. **Done, correctness failed:** native L1+L2/no-L3 baseline captured on frozen L1 compute settings with Full device 65,536, SWA 40,960, write_through and 2 GiB Host. Actual `server_info` proves L3 absent. The pressure workload returned 10,306 cached tokens but 63/64 scored continuation logprobs differed from device reference (max 3.4926 nats), and top-5/greedy mismatched; immediate repeat reproduced. Record: `runs/baseline-assessment-20261210.md`, raw `runs/l2-baseline-20261210T053000Z/l2.json`. Do not run performance cells until this restores correctly.
2. Perform detailed source audit with tests and old r60/r61 references; classify each requested behavior: already native, missing, or structurally inapplicable. Confirmed absent in current HEAD: write_through Full duplicate reclaim/prefix-closed bottom-up release; demand-driven reclaim bound; floor-aware write_back backup precheck + ACK redrain; operation-owned async anchor pins. Existing SWA separate host LRU, write_back Full duplicate tracking, transfer lock/pending barriers and multi-pool allocation rollback must be preserved.
3. Diagnose current one-position restore-boundary behavior across Full/SWA promotion and transfer mapping. Historical T019.2 saw a similar shape; it is a clue, not proof of identical cause. Reproduce with suffix bisection/targeted byte or ownership inspection in current source. Do not port code until an exact failing invariant is found.
4. For confirmed gaps implement small changes through named extension points; extend lifecycle tests (including current v1 Full+SWA subpool geometry and async cancel ownership). Run focused tests.
5. Repeat actual L2 correctness/pressure/cancellation probes using L2-only (no L3). Validate Full/SWA transfer bytes, host restore, duplicate reclaim respecting in-flight owners/locks, and bounded write_back reservation/backup behavior.
6. After correctness passes, run paired L1 vs L1+L2 fixed workloads with frozen compute, context and pool envelope. Report throughput, prefill/decode distinction where available, cache hits and transfer costs; all requests must succeed.
7. Update final M03 report, task/plan/frontier, commit and push. No L3 Extent migration.

## Durable run artifacts
Create task-specific directories under `control/sglang-1.0-gemma4-12b-l1-cache-migration/runs/`; each GPU run records command, identity, start/deadline, actual server configuration, output and cleanup. Do not copy the old checkout's runtime results as local evidence.
