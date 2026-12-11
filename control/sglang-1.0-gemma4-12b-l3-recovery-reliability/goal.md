# M05 — L3 recovery reliability and scheduling adaptation

Status: COMPLETE (2026-12-11)

## Goal
On branch `v1.0-3090-gemma4`, keep the v1.0 native storage-prefetch recovery mechanisms and validate/fix their behaviour under missing pages, sidecar read failure, host-capacity pressure, request cancellation, delayed ACKs, and `wait_complete` stalls. Do not port the legacy recovery state machine or Ready Horizon. Do not change M02/M03/M04 frozen compute, capacity, scheduler, allocator-owner, or reclaim policy, and do not reopen Extent backend optimisation.

## Native mechanisms to preserve
- `StoragePrefetchRetries` and its queue-order/lead-head rules.
- `allocate_storage_hit` and its host-capacity/atomic staging contract.
- `_check_hybrid_prefetch_result` all-or-nothing Full/SWA recovery.
- `CacheRequestHandle(rid, attempt_id)` identity.
- Native prefetch ACK drain and buffer ownership: no host buffer may be released or reused before the IO that writes it has confirmed completion.

## Scope
- Reproduce the scenarios with the existing `HiCacheStorageFailureInjector` and CPU tests, using the V100 E051/c3212da455 behaviour as a reference only where its source is actually available. The V100 host is currently unreachable; do not invent its contents.
- Faults: missing page; SWA/sidecar read failure; host-capacity rejection; request cancellation/abort; late ACK from a retired or older operation/attempt.
- Full/SWA failure must discard the whole hybrid result and recompute; no partial mixed-cache publish.
- For `wait_complete`, first reproduce a no-progress stall under controlled delay/fault injection. If confirmed, extend `_StoragePrefetchWait` and `_vote_prefetch_deadlines` with no-progress detection:
  - record real stage progress per operation/attempt (KV completed tokens and sidecar completion);
  - refresh the budget only on real joint progress;
  - Full completion alone must not be treated as SWA completion;
  - decide after the scheduler ACK drain, in the per-tick vote;
  - on expiry use the existing terminate/retire path and record a distinct `prefetch_stalled` reason;
  - never release or reuse staging before the IO owner confirms the end of the IO.
- Do not add a second scheduler, a new lock hierarchy, or force-release resources to end a wait.
- Reuse per-request storage metrics and existing counters to attribute storage hit, actual L3 restore, H2D load-back, recompute, capacity rejection, and wait time. Do not port the old telemetry collector.
- Run bounded c32 multi-round stress and fault recovery on an independent, bounded storage namespace.

## Constraints
- Work only in `/home/ubuntu/workspaces/3rdparty/sglang-1.0`, branch `v1.0-3090-gemma4`; keep `../sglang-hicache` read-only. Push only task-owned commits.
- Preserve M02 settings: `max_total_tokens=1146880`, realized Full 1,123,829, SWA 40,960, `max_running_requests=32`, `swa_full_tokens_ratio=0.8`, and accepted compute/runtime flags.
- Preserve M03 Rust TreeCore and `SGLANG_HICACHE_SKIP_HOST_DUPLICATE_RECLAIM=True`.
- Preserve M04 Extent transaction/replay behaviour; no Extent optimisation or new namespace copies.
- Disk is ~6.2 GiB free. Do not make unbounded namespace copies or accumulate large traces. Use a small independent test store and delete only this task's own temporary data.
- GPU work requires `/tmp/f1-r16b-gpu-exclusive.lock`, preflight of processes/ports/GPU/disk, bounded execution, durable logs, and cleanup. Do not delete other tasks' artifacts.

## Completion
1. A CPU reproduction shows a `wait_complete` no-progress stall (or a documented reason it cannot occur) and the affected ownership path.
2. Fault injection covers missing page, SWA read failure, capacity rejection, cancellation, and late ACK; Full/SWA failure is all-or-nothing with no partial publish.
3. A minimal progress-aware wait fix, if required, passes regressions for real progress refreshing the budget, Full-with-pending-SWA not counting as complete, post-ACK-drain decision, distinct `prefetch_stalled` reason, and no buffer release before IO confirmation.
4. Per-request metrics attribute storage hit, L3 restore, H2D, recompute, capacity rejection, and wait time.
5. Bounded c32 multi-round stress plus injector fault recovery completes with no leak/double-release/hang and returns to baseline behaviour.
6. Final report covers replaced historical mechanisms, reproduced defects/fixes, recovery/concurrency/resource conservation, performance attribution, acceptance, residual risks, and Git state.
