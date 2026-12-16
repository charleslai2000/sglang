# T007-F — SWA MatchEnd MRU refresh experiment

Status: ACTIVE
Work area: `experiments/`

## Objective

Correct the frozen T007-E cadence/window evidence, implement and test the single default-off SWA MatchEnd MRU-suppression hypothesis, and establish its CPU mechanism and multi-round effect with production Rust TreeCore.

## Inputs

- Baseline `ee103a441402d66ba1de1e8d94212efb4c22e0b2` and existing annotated tags.
- E/F original and interval=128 JSON under `/data/tmp/T007/T007-E-20261216/`.
- T007-D/E Rust CPU driver, fixture, Inspector, allocator, Oracle, and checkpoint lifecycle.

## Completion

See `goal.md`: corrected analysis with reproducible source; paired E/F send0–42 OFF/ON; if minimal recovery occurs, paired 800-request E/F histories at production retirement cadence; focused correctness tests; capacity and ownership reconciliation; two compact review files; final commit/tag and remote verification.

## Result

WIP correction: `reconcile_t007_e.py` compares all 43 request rows and reclassifies send41 node slots against the actual frozen as-of-send endpoint windows. It confirms identical interval=128/original hit fields and disproves the earlier 9,945/9,690 “other leaf” count, which used future round-1 endpoint data.

## Remaining

Rust implementation, boundary/locking tests, minimal paired replay, conditional full histories, final evidence files, and freeze/push remain.
