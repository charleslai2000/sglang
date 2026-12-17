# T001 — GPU endpoint protection and native lifecycle

Status: ACTIVE

## Work area

`python/sglang/srt/mem_cache`, `python/sglang/srt/managers`, and
`experiments/t007-m-gpu-endpoint-protection`.

## Objective

Implement the opt-in T007-J/K endpoint lock handoff on the real cache and
Scheduler path, then verify cache-hit correctness, concurrent endpoint
lifecycle, and bounded GPU pressure behavior within the original KV budget.

## Inputs

The user-provided T007-M Goal, frozen K/L/R1 results, M06 C8-L1 command and
model, and T007-J endpoint manager implementation.

## Completion

Native GPU sizing and `joint_lru` verified; the experimental flag defaults off;
accepted actual matches and finished checkpoints drive endpoint handoffs; abort,
retraction, reset, flush, and shutdown ownership are accounted for; cold/cache
outputs agree under a shape-matched reference and existing frozen standards are
reported accurately; bounded concurrent pressure captures reclaim and liveness;
two review files, WIP/final commit, annotated tag, and remote/worktree status are
recorded.

## Result

The native GPU path and budget-compliant Unified allocator are verified. The
default-off adapter ran in production Scheduler/model forwards. An initial
whole-prompt cold vs cached output mismatch reproduces in fixed pools and Unified,
with and without the adapter. A minimal diagnostic at Prefill size 1,023 makes
the cold computation use the same 1,023+1 shape as the cached request and yields
identical greedy IDs/logprobs. The evidence points to shape-sensitive numerical
variation, not an adapter-only failure; strict original-shape parity remains
unverified.

Real E/F three-round chains completed. E fixed history selected P after exact
1,024 and 2,304 Full/joint matches. F used actual generated output history and
selected D after 1,279 and 2,559 Full/joint matches. A separate two-client overlap
and high-pressure run is active.

## Remaining

Audit the active run, capture actual joint reclaim/victims and final-round
correctness/liveness, verify all resources and locks return, then make the final
commit/tag and the two review files. No 40-client Poisson serving matrix or
production GO is in scope.
