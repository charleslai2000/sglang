# T001 — SWA retention mechanism and reclaimable-space evidence

Status: COMPLETE WITH EVIDENCE LIMITS (2026-12-16)
Work area: `experiments/`, source review

## Objective

Explain why E/F lose the reusable SWA path, whether the cause is driver semantics, the native retention mechanism, eviction granularity/order, or work-set pressure; quantify live endpoint-window unions and slots reclaimable without damaging them.

## Inputs

- Baseline: `4782dae8da50d2efb22f827e1d6ad0290338b223`
- T007-D: `/data/tmp/T007/T007-D-FINAL.md` and immutable E/F JSON cells.
- Production sources at the baseline and official `v1.0.0`; upstream #34565 and #26907.

## Completion

Source call graph and Python/Rust distinction are documented. E/F are replayed only through send42 with Inspector physical-slot accounting at required stages; the production interval=128 sensitivity replay also completes. Allocator/TreeCore state reconciles. Two review files are delivered under `/cache/tmp/sglang-1.0/`. Experiment-only changes are committed and tagged.

## Result

First capacity pressure is send41 and first joint/Oracle failure is send42 for both E and F. OOW freeing and Rust SWA branching are active. At send41, SWA allocation shortfall causes the independent SWA LRU walk to tombstone unlocked future endpoint windows on internal nodes; the same nodes retain Full KV, which explains the Full-hit/joint-miss split. Full leaf eviction also releases SWA/Full values together (510 slots in E's first pressure; F's decode follow-up removes 255 each). The current endpoint window union plus incoming allocation fits the SWA capacity, so total window working-set excess is not evidenced as the first cause in this serial fixture.

## Remaining

No remaining T007-E work. This is a serial CPU mechanism finding, not a causal claim for concurrent/overlap production scheduling.

## Evidence

- `/cache/tmp/sglang-1.0/T007-E-source-review.md`
- `/cache/tmp/sglang-1.0/T007-E-mechanism-evidence.md`
- `/data/tmp/T007/T007-E-20261216/`
