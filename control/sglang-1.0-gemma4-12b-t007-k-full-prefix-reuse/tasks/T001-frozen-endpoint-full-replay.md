# T001 — Frozen endpoint 20-round CPU replay

Status: ACTIVE
Work area: `experiments/`

## Objective

Extend T007-J's validated endpoint protection to the full frozen 40×20 E/F workload at the original KV byte budget.

## Inputs

T007-J final commit/tag, its endpoint runner and CPU artifacts, native Rust Inspector, D lifecycle/fixture/Oracle and K's frozen experiment contract.

## Completion

Both mode-switch checks; E/F 800-request identity and Oracle checks; all-round capacity/protection/reclaim summaries; first real failure evidence if any; final resource cleanup; two review materials; pushed final commit and annotated tag.

## Result

The joint-capacity observer and per-round audit cadence are implemented in the reused J runner. The real-request P→D and D→P mode-switch cases passed with exact Oracle, Full and joint lengths and complete lock cleanup. The E full cell is running; no 800-request result is claimed yet.

## Remaining

Complete the mode-switch checks, E/F full runs, evidence, and freeze.
