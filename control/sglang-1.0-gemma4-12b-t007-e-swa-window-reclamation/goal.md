# T007-E — SWA window retention and reclaimable capacity

Status: COMPLETE WITH EVIDENCE LIMITS (2026-12-16)

## Objective

Determine the source mechanism and measured reclaimable space behind SWA effective-window retention failures, using frozen T007-D E/F and a bounded CPU replay through send42.

## Baseline and authority

- Baseline: `4782dae8da50d2efb22f827e1d6ad0290338b223` (T007-D final); leave T007-D results and tag frozen.
- CPU-only; use the actual Rust TreeCore and its Inspector. GPU, L2/L3, full performance matrix, capacity search, production code/default/policy changes are out of scope.
- Compare official v1.0.0, this candidate, upstream PRs #34565 and #26907, and production Scheduler behavior.

## Required evidence

Trace flag/config activation, Python cache/component hooks, Rust insertion/locks/LRU/eviction, and Full collateral eviction. Compare the production chunked-prefill/decode/checkpoint lifecycle to T007-D `run_request`. Reuse T007-D E/F, replay only through send42, and capture physical-slot-deduplicated endpoint-window unions, outside-window/shared/locked/reclaimable/split-required slots, actual victims and LRU order at the requested lifecycle points. Reconcile allocator and TreeCore capacity. Oracle data is offline-only.

## Completion

Two review Markdown files are present under `/cache/tmp/sglang-1.0/`; bounded CPU replays of frozen E/F through send42 reproduce the joint-hit loss and store durable Inspector evidence. Production default interval=128 sensitivity replays match the original driver request hit fields. Source chains, scheduler comparison, first-failure victims, capacity accounting, and evidence limitations are documented. Experiment-only code and control records are committed/pushed with a distinct annotated tag. T007-D remains unchanged.

## Result

With OOW freeing enabled and Rust TreeCore active, send41 SWA capacity pressure evicts unlocked SWA values on c02's future window path. The internal SWA-only tombstone leaves Full values, so send42 retains Full hit while joint hit is zero. Leaf victims also cause measured Full collateral frees. At send41 the unique current endpoint window union (49,841 slots) plus the allocation demand fits within SWA=52,480, so aggregate window working-set overflow is not supported as the first cause in this serial replay. E and F both first pressure at send41 and first Oracle miss at send42. Production interval=128 sensitivity replay does not shift these outcomes.

## Evidence and limitations

- Inspector accounting: every captured Full/SWA capacity equation reconciles; no duplicate physical slot references; Inspector reads do not issue match probes.
- Scheduler comparison found chunked prefill checkpoints, request matching/locking, final checkpoint/release and final un-forwarded output handling aligned with the driver. The driver’s every-token post-decode retirement differed from Scheduler’s pre-decode interval=128 path; bounded interval/frontier sensitivity replay on E/F kept the same hits and send42 failure.
- The result establishes a deterministic serial CPU mechanism, not the cause of every low-hit production schedule. Concurrency, overlap scheduling and GPU forward were not reproduced.
- Review files: `/cache/tmp/sglang-1.0/T007-E-source-review.md` and `/cache/tmp/sglang-1.0/T007-E-mechanism-evidence.md`.
- Machine evidence: `/data/tmp/T007/T007-E-20261216/`.
