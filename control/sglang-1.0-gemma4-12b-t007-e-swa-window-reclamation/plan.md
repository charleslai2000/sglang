# T007-E plan

Status: ACTIVE

## Established

- Repository baseline is T007-D final `4782dae8da50d2efb22f827e1d6ad0290338b223`.
- T007-D E/F artifacts show first capacity pressure at send41 and first Oracle miss at send42; those full cells will not be rerun.
- The current branch has `SGLANG_OPT_UNIFIED_CACHE_FREE_OUT_OF_WINDOW_SLOTS=True`; the option is read by Python cache insertion/component cleanup even with Rust TreeCore.
- Upstream #34565 merged the SWA branching-point path and cites a Rust port #37584; #26907 was closed after maintainers chose insertion-time checkpoints behind the existing flag as the current approach.

## Frontier

1. Finish the bounded E/F replay with Inspector snapshots at pressure, post-prefill, post-decode retirement and finished release.
2. Validate endpoint window attribution, victim order, slot/allocator conservation and production Scheduler parity.
3. Complete the two `/cache/tmp/sglang-1.0/` review files; run focused CPU checks; WIP commit/push; final commit and annotated tag.
