# T007-B-R1 — Lock and capacity validation

Status: COMPLETE
Work area: experiments

## Objective
Mirror production prefill admission locks in the CPU lifecycle driver, prove prefix protection across first suffix allocation and native lock transfer/release, rerun the original Oracle and 40×20 four-cell experiment, and report pre-reclaim capacity arithmetic.

## Inputs
- User's R1 objective in the active thread.
- Baseline `8e4afcebfa6b93012e3822d81b2a18378b8e62c0`.
- Production `schedule_policy.py`, `common.py`, `UnifiedRadixCache` checkpoint/release.
- Existing T007-B fixture/code/artifacts and preserved annotated tag.

## Completion
- [x] Lock lifecycle and immediate post-init prefix capture mirror production.
- [x] Exact two-round Oracle and targeted prefix-protection assertions pass.
- [x] Revised A/B/C/D 800-request cells complete and old/new results are compared.
- [x] First SWA reclaim reports actual available, demand, shortfall, and Inspector prompt/generated occupancy; send-32 arithmetic reconciles.
- [x] One Markdown under `/data/tmp/T007/` contains full incremental diff, evidence, final commit/tag and remote sync status.
