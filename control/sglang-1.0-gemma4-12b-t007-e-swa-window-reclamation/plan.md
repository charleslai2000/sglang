# T007-E plan

Status: COMPLETE WITH EVIDENCE LIMITS (2026-12-16)

## Established

- Repository baseline is T007-D final `4782dae8da50d2efb22f827e1d6ad0290338b223`.
- T007-D E/F artifacts remain frozen. Bounded E/F replays through send42 matched their first 43 prompt hashes and hit fields; full cells were not rerun.
- The current branch has `SGLANG_OPT_UNIFIED_CACHE_FREE_OUT_OF_WINDOW_SLOTS=True`; Python cache/component lifecycle hooks call the actual Rust TreeCore for matching, locking, insertion and eviction.
- Upstream #34565 merged SWA branching-point checkpointing; #37584 ported it to Rust. #26907's eviction-time suffix trimming proposal was closed after maintainers chose insertion-time checkpoints under the existing option.
- send41's unlocked endpoint windows were LRU victims under independent SWA shortfall. Internal SWA tombstones kept Full values; send42 consequently had Full hit but joint hit 0. Capacity equations reconciled exactly.
- Production pre-decode interval=128 sensitivity replays matched D's request hit outcomes in both E/F; no first-pressure or first-miss shift.

## Frontier

1. Completed E/F and interval=128 sensitivity replays through send42 with Inspector pressure, prefill, decode retirement and finished release snapshots.
2. Completed endpoint attribution, victim/LRU analysis, capacity conservation and Scheduler comparison.
3. Review files and experiment driver are ready; final annotated tag and remote identity are recorded at closeout.

## Evidence boundary

The result demonstrates this serial CPU mechanism for the frozen E/F fixture. It does not establish production concurrent/overlap scheduling attribution or GPU behavior.
