# Plan — T007-D

Status: ACTIVE

- Source baseline is T007-C final `d405c8eb3b84a65deae889f64afbf178b491aac1`; T007-C source, artifacts, and tag remain frozen.
- Gemma4 config shows 8 Full and 40 SWA layers. At FP8 (1 byte/element), the production configurator geometry is 8,192 Full B/token and 163,840 SWA B/token. Fixed budget is computed from Full=1,123,829 and SWA=40,960; page-size alignment is 1 token.
- Equal-budget candidate pairs: (Full=919,029, SWA=51,200) and (Full=893,429, SWA=52,480). Run only four new native-finished cells; reuse T007-C A/B artifacts.
- The T007-C driver has been copied into `experiments/t007-d-equal-budget/` and adapted to run a single parameterized cell. Current frontier is implementation, validation, four bounded CPU runs, result synthesis, and final identity.
- Output root: `/data/tmp/T007/T007-D-20261216/`; final single report: `/data/tmp/T007/T007-D-FINAL.md`.

## Remaining
- Add budget-geometry assertions and per-round joint/input reporting; run focused tests and fixture verification.
- Execute four added cells, inspect capacity events and first failures, synthesize six-cell report and full T007-C-relative diff.
- Commit/push staged batches; verify remote annotated tag and leave no T007-D source changes uncommitted.
