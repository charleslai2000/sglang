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

In progress. Native GPU startup proved Rust `joint_lru`; the first run exceeded
the byte ceiling by 77,467,648 B. A first opt-in adapter run loaded the feature
but allocated an arena equal to the full byte ceiling before accounting for the
separate request table, so it was stopped before requests. No over-budget request
was sent. Startup now records the actual fixed terms and request-table shape;
the corrected run measured total sizing below the cap. Its first real Prefill
and Decode exposed an Inspector-only lock-ref method unavailable in the
production adapter, causing a Scheduler exception before request completion.
The next run showed that Full device-lock receipts legitimately omit UUIDs
because they lock to root, while the SWA receipt carries the window-boundary
UUID. Validation now follows those native receipt semantics, and the next
request reached a successful endpoint handoff. Repeating the same frozen
1,024-token input cached 1,023 tokens but produced different greedy output IDs;
the smoke stopped before E/F chains. Endpoint-off native Unified and ordinary
fixed-pool controls both reproduce the divergence; two cold executions match
each other exactly. The first warm token differs and all 256 outputs then
diverge, so cache-hit Prefill behavior is the current blocker. Endpoint-ON
match/receipt logs remain to distinguish an added adapter effect. Multi-round
and pressure validation will stop if the adapter pair retains this failure.

## Remaining

Correct sizing, execute GPU validation, review observed lifecycle failures,
finalize evidence and version identity.
