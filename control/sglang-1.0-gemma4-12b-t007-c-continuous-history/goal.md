# T007-C — Continuous history and prompt-only retention

Status: COMPLETE

## Objective
Compare fixed-history divergence with deterministic continuous-generation history under the frozen T007-B-R1 CPU cache lifecycle, and quantify whether finished-output checkpointing retains useful generated branches under SWA pressure.

## Scope
- Baseline `39d416635dd8e7de66c4e0193cf0b563aa3b3860`; freeze T007-B-R1 and all existing tags/results.
- Reuse Rust TreeCore, Inspector, admission locking, fixture hashes/order, Full/SWA capacities, window, chunking, and full request lifecycle.
- Run B/C/D; reuse T007-B-R1 D result as A.
- C/D are CPU-only counterfactuals using production `release_kv_cache(checkpoint=False)`, with normal prompt checkpoints, decode allocations, locking, and capacity eviction.
- No production source, defaults, scheduler, GPU, M06 rerun, or L2/L3 changes.
- Deliver a single Markdown in `/data/tmp/T007/` with four-cell evidence and complete diff relative to R1.

## Completion
All four cells are reconciled with R1 D; the exact two-round oracle and prompt-only release semantics pass; per-round and cross-client/same-client oracle accounting, capacity/reclamation evidence, first-mismatch evidence, release semantics, commit/tag, and remote sync are in the single report.
