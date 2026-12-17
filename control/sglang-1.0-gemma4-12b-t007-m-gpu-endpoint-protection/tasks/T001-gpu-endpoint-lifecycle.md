# T001 — GPU endpoint protection and native lifecycle

Status: ACTIVE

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

In progress. The first native startup proved the Rust/joint path but exceeded the
byte ceiling by 77,467,648 B, so it is diagnostic only. A default-off cache-local
adapter has been added; no qualifying GPU run has used it yet.

## Remaining

Correct sizing, execute GPU validation, review observed lifecycle failures,
finalize evidence and version identity.
