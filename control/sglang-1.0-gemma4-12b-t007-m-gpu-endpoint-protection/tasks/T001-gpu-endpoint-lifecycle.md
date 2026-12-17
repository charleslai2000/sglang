# T001 — GPU endpoint protection and native lifecycle

Status: BLOCKED

## Work area

`python/sglang/srt/mem_cache`, `python/sglang/srt/managers`, and
`experiments/t007-m-gpu-endpoint-protection`.

## Objective

Implement the opt-in T007-J/K endpoint lock handoff on the real cache and
Scheduler path, then prove cold/warm correctness and bounded GPU pressure
behavior within the original KV byte budget.

## Inputs

The user-provided T007-M Goal, frozen K/L/R1 results, M06 C8-L1 command and
model, and T007-J endpoint manager implementation.

## Completion

Native GPU sizing and `joint_lru` verified; the experimental flag defaults off;
accepted actual matches and finished checkpoints drive endpoint handoffs; abort,
retraction, reset, flush, and shutdown ownership are accounted for; cold/cache
outputs agree under available frozen standards; bounded pressure captures
reclaim and liveness; two review files, WIP/final commit, annotated tag, and
remote/worktree status are recorded.

## Result

The native GPU path loaded and stayed below the byte cap. The default-off
endpoint adapter reached real Scheduler Prefill/Decode, checkpoint, endpoint
handoff, and flush/reset. The repeated 1,024-token prompt matched 1,023 tokens;
the exact frozen endpoint rule classified that as partial and conservatively
retained both P and D. The native Full/SWA TreeLock receipts and protected
counts were recorded.

Correctness is BLOCKED: endpoint-off Unified Memory, endpoint-off ordinary
Full/SWA pools, and endpoint-on Unified Memory all reproduce the same cold/warm
greedy divergence. Cold execution repeated exactly. The cached path differs at
the first generated token and across all 256 output IDs; therefore the blocker
is shared cache-hit Prefill/FP8 behavior, not evidence of an endpoint adapter
regression. E/F chains, interleaved clients, and pressure were not run because
this minimal required output-correctness gate failed. No production algorithm
or default changed.

## Remaining

Remaining: upstream/model-stack resolution or an explicitly authorized
correctness criterion for the cache-hit divergence, then E/F and pressure
validation. The present negative result is frozen with review evidence; it is
not PASS or production GO.
