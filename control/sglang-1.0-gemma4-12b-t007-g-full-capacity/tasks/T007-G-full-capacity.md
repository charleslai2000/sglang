# T007-G — Full pressure mechanism and reuse ceiling

Status: DONE
Work area: `experiments/`

## Objective

Attribute continuous joint misses at Full capacity and test the Full-only high-capacity counterfactual with real Rust TreeCore and the frozen T007-F CPU lifecycle.

## Inputs

- Baseline `993aab1ef4857303618badc44f8266fa1b7876f1`.
- T007-F ON E/F interval=128 JSON, fixture generator, Oracle, Inspector binary, and lifecycle.
- Frozen FP8 pool geometry and original 15,917,293,568-byte budget.

## Completion

Follow `goal.md`. Use direct victim/path evidence for causal claims; otherwise label cause UNKNOWN. New runs reconcile ownership after every release. Do not rerun valid OFF matrices or modify production policy.

## Result

Serial CPU evidence closes the first Full-pressure miss and shows that restoring Full to 1,123,829 while keeping SWA=52,480 preserves all Oracle joint prefixes for E/F across 800 requests (20 rounds). The counterfactual exceeds the original KV byte budget by 1,887,436,800 bytes and is not a deployment recommendation. The direct victim chain, pressure boundaries, and evidence limitations are recorded in `/cache/tmp/sglang-1.0/review-evidence-<final-commit>.txt`.

## Remaining

None. Final commit/tag and remote synchronization are the completion record.
