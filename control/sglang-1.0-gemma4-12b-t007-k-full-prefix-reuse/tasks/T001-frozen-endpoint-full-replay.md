# T001 — Frozen endpoint 20-round CPU replay

Status: DONE
Work area: `experiments/`

## Objective

Extend T007-J's validated endpoint protection to the full frozen 40×20 E/F workload at the original KV byte budget.

## Inputs

T007-J final commit/tag, endpoint runner and CPU artifacts, native Rust Inspector, D lifecycle/fixture/Oracle and K frozen experiment contract.

## Completion

Real-request P→D and D→P mode-switch checks; E/F 800-request identity and Oracle checks; all-round capacity/protection/reclaim summaries; correctness and cleanup; two review files; frozen and pushed commit plus annotated tag.

## Result

Both mode switches passed: all six requests had exact Full=joint=Oracle lengths, mapping errors were zero, and cleanup left zero endpoint records or protected tokens. E/F each completed all 800 fixture rows and each request's Full and joint hit equaled its independent Oracle. Totals were E 9,533,447 and F 9,727,247. The original arena and total byte budget were unchanged; maximum request occupancy was 15,911,755,776 B of 15,911,919,616 B. There were zero capacity overflows, ordinary-component fallbacks, owner mapping failures, allocator accounting errors, or final ownership leaks. Full round, pressure, switch, cleanup and hash evidence is in `/cache/tmp/sglang-1.0/review-evidence-<final-commit>.txt`; raw artifacts are under `/data/tmp/T007/T007-K-20261217/`.

## Remaining

None for this Goal. This result covers deterministic CPU serial fixture replay only; it does not qualify GPU behavior, concurrent Scheduler behavior, or production deployment.
