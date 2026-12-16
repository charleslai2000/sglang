# T001 — SWA retention mechanism and reclaimable-space evidence

Status: ACTIVE
Work area: `experiments/`, source review

## Objective

Explain why E/F lose the reusable SWA path, whether the cause is driver semantics, the native retention mechanism, eviction granularity/order, or work-set pressure; quantify live endpoint-window unions and slots reclaimable without damaging them.

## Inputs

- Baseline: `4782dae8da50d2efb22f827e1d6ad0290338b223`
- T007-D: `/data/tmp/T007/T007-D-FINAL.md` and immutable E/F JSON cells.
- Production sources at the baseline and official `v1.0.0`; upstream #34565 and #26907.

## Completion

Source call graph and Python/Rust distinction are documented. E/F are replayed only through send42 with Inspector physical-slot accounting at required stages; allocator/TreeCore state is reconciled. Two review files are delivered under `/cache/tmp/sglang-1.0/`. Experiment-only changes are committed and tagged.

## Result

Pending bounded replay and final source correlation.

## Remaining

Complete replay, inspect snapshots/victims, verify scheduler lifecycle, write review files, commit/push/tag.
