# M03 — Gemma4 12B L2 Host Cache migration

Status: ACTIVE

## Goal
On the `v1.0-3090-gemma4` branch, establish the actual native SGLang v1.0 L1+L2 HiCache behavior on top of the user-frozen M02 production configuration, with L3 disabled. Preserve the official `UnifiedRadixCache`, `UnifiedTreeCore`, `HybridCacheController`, resource ownership model, and current component/pool architecture. Compare exact v1 code against historical r60/r61 and accepted T019.2 evidence, then narrowly fill confirmed gaps using existing mechanisms. Validate L2 Host↔Device restoration, Full/SWA bytes and lifetimes, capacity pressure, duplicate reclamation, write_back reserve/backup bounds, and asynchronous cancellation/ownership. Finish paired L1 vs L1+L2 performance cells on fixed workloads. No new cache algorithm and no L3 Extent migration.

M02 is accepted by explicit user direction at its documented limited scope; frozen production settings are input to M03. Preserve the quality/equivalence caveat and do not repeat model-quality, capacity, or compute-operator tests.

## Scope and constraints
- Work only in `/home/ubuntu/workspaces/3rdparty/sglang-1.0`, branch `v1.0-3090-gemma4`; do not modify the sibling `sglang-hicache` worktree. Historical source/reports are read-only references.
- Keep the current frozen production compute/config: official Q4_0 GGUF, Humming, fused Q6_K head, FP8 E5M2 KV, CTA2, full decode Graph, SWA pool 40,960, context 32,768, chunked prefill 2,048, and established memory fraction/capacity settings. No recalibration of capacity or model/operator correctness.
- First produce a real native L1+L2 / no-L3 recovery baseline before implementation changes. Record actual `server_info`/args proving L3 storage is absent, L1-to-host demotion, Host-to-Device restoration and lifecycle counters.
- Preserve `UnifiedRadixCache`, `UnifiedTreeCore`, `HybridCacheController`, and modern allocation/resource ownership. Use existing integration points `UnifiedTreeCore.drive_host_eviction`, `_reclaim_full_host_duplicates`, `UnifiedRadixCache.evict_host`, and `HybridCacheController.allocate_host_transfers`; expand current mechanisms rather than copying old modules.
- Investigate and migrate only verified gaps: write_through duplicate host-copy reclaim; Full Host prefix continuity and bottom-up reclaim; independent SWA duplicate lifecycle; write_back capacity reservation and bounded backup/restore; lock/resource ownership through asynchronous transfers/cancellation.
- Reuse historical lifecycle tests and T019 facilities by adapting/copying only task-owned harnesses into this repository; no edits to the sibling tree. Hardware service/bench work is bounded and serialized using `/tmp/f1-r16b-gpu-exclusive.lock`, with durable output, explicit deadline and guaranteed cleanup.
- No new algorithm, no L3 Extent work, no model quality/capacity/operator retesting. Retain passed M02 evidence and existing unrelated worktree modifications.
- Commit/push coherent WIP promptly and finish the milestone without relaxing acceptance. Keep the report's claims tied to the actual code/run and state unresolved limitations accurately.

## Completion
1. Native v1 L1+L2/no-L3 recovery baseline captured before implementation.
2. Source audit identifies which requested behaviors are already upstream and which are missing, with exact locations and historical comparison.
3. Narrow implementation and regression tests cover justified gaps, including asynchronous ownership/cancellation and independent Full/SWA lifecycles.
4. Actual L2 probes demonstrate real demotion and Host→Device recovery with Full/SWA data validation; capacity/duplicate pressure and bounded backup/restore tests pass.
5. Matched L1 and L1+L2 performance workloads complete without failed requests; report phase/workload throughput and resource/config identity.
6. Final report covers official-native capability, migrated optimizations and upstream replacements, correctness/lifecycle evidence, L1/L2 performance, remaining risks and exact Git state. No L3 and no full M02 equivalence claim.
