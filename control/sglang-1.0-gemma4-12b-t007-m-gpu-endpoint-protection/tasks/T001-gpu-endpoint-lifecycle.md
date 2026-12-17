# T001 — GPU endpoint protection and native lifecycle

Status: DONE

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

The native GPU path and budget-compliant Unified allocator were verified. The
default-off adapter ran through real Scheduler admission, Prefill/Decode,
checkpoint, endpoint lock handoff, release, retraction/re-admission, native
joint-LRU victims, and cache flush. E/F each completed 80/80 requests in two
concurrent 40-client waves. Round 1 achieved Full/joint=Oracle for E (40,960
tokens) and F (51,160 tokens); first-wave cross-client timing left 3 E and 1 F
shared-prefix Oracle tokens unavailable at match time. E exercised 3 retractions
and 3 same-RID re-admissions; 90 repeated `NO_TOKEN` rejected match candidates
were recorded for one request and are not attributed specifically to
chunk-budget exhaustion. F had no retractions. The final run captured 210 native
victims and stayed within the fixed byte budget.

After a reproduced retraction lifecycle exception, the prompt checkpoint hook
was extended to resolve P at an already committed prompt boundary crossed by
resumed Prefill using native `touch_prefix`. E's pressure test completed with
three retractions after this fix. A reset smoke measured Full/SWA protected
state and endpoint records at zero after flush.

Cold vs cached output IDs differed at the frozen 2048 Prefill shape in all three
baseline/adapter arms; a 1023+1 diagnostic pair was exact. Exact numerical parity
at the original shape remains unverified and is recorded as Prefill-shape-
sensitive numerical variation.

## Completion

Final control and review evidence is in the final commit and annotated follow-up
tag. No full 20-round GPU matrix, Poisson serving run, GPU performance claim, or
production GO is included.
