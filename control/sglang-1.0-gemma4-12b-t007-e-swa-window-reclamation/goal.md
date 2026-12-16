# T007-E — SWA window retention and reclaimable capacity

Status: ACTIVE

## Objective

Determine the source mechanism and measured reclaimable space behind SWA effective-window retention failures, using frozen T007-D E/F and a bounded CPU replay through send42.

## Baseline and authority

- Baseline: `4782dae8da50d2efb22f827e1d6ad0290338b223` (T007-D final); leave T007-D results and tag frozen.
- CPU-only; use the actual Rust TreeCore and its Inspector. GPU, L2/L3, full performance matrix, capacity search, production code/default/policy changes are out of scope.
- Compare official v1.0.0, this candidate, upstream PRs #34565 and #26907, and production Scheduler behavior.

## Required evidence

Trace flag/config activation, Python cache/component hooks, Rust insertion/locks/LRU/eviction, and Full collateral eviction. Compare the production chunked-prefill/decode/checkpoint lifecycle to T007-D `run_request`. Reuse T007-D E/F, replay only through send42, and capture physical-slot-deduplicated endpoint-window unions, outside-window/shared/locked/reclaimable/split-required slots, actual victims and LRU order at the requested lifecycle points. Reconcile allocator and TreeCore capacity. Oracle data is offline-only.

## Completion

Two review Markdown files are present under `/cache/tmp/sglang-1.0/`; a bounded CPU replay reproduces the send42 failure and stores durable machine-readable evidence; source and factual limitations are documented; experiment-only code and control records are committed/pushed with a distinct annotated tag. T007-D remains unchanged.
