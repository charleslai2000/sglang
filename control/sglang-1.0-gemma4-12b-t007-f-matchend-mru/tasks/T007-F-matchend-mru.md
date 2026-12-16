# T007-F — SWA MatchEnd MRU refresh experiment

Status: COMPLETE WITH LIMITATIONS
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

E/F frozen original versus interval=128 evidence matches 43/43 requests on prompt hash, Oracle, Full and joint hits. The corrected v3 analysis uses the union of each client's R0 Prompt and Finished windows: c00 R0 and R1 each have 1,278 unique SWA slots, with no intersection; the earlier 9,945/9,690 future-endpoint leaf count is invalid.

The default-off Rust gate is built into the same Inspector binary for OFF/ON (SHA256 `67ad2f3f...ca90f3d`). At send40 it triggers with `Q/H/W/P` E `2303/1024/1023/1`, F `2303/1279/1023/1`; OFF moves old c00 nodes to the MRU head while ON leaves their pre-match ranks unchanged. send41 then reclaims c00's obsolete nodes in ON without damaging the inspected other-client windows. send42 joint rises from 0 to E 1,024 and F 1,279, equal to each independent Oracle.

All four 800-request interval=128 cells completed and validated 800/800 frozen prompt hashes. Joint totals are E OFF/ON `2,074 / 7,207,945`, F OFF/ON `2,584 / 7,375,990`. ON preserves the Oracle joint prefix through round 16; the first independent Full shortage occurs at E send697 and F send698, versus send704 in both OFF cells. The candidate therefore improves reuse substantially before a real Full-capacity limit, which starts 6–7 requests earlier under ON. F OFF's first failure is a 255-token leaf cascade caused by SWA-only pressure; ON avoids it.

Rust tests: 980 passed, 0 failed, 1 ignored. Review files: `/cache/tmp/sglang-1.0/review-code-<final-commit>.txt` and `review-evidence-<final-commit>.txt`.

## Closeout

This remains serial CPU mechanism evidence; it does not model production concurrency or grant production GO. See the two review files for per-round data, compact victim records, exact source diff, binary/build limitations, hashes, commit and tag identity.
