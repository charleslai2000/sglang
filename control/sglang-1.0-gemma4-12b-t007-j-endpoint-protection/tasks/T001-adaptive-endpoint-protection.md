# T001 — Adaptive endpoint protection CPU mechanism

Status: DONE
Work area: `experiments/`

## Objective

Complete T007-J using native upstream Radix splitting and receipt-based component locks at the frozen T007-I budget.

## Inputs

T007-I baseline/tag, I native cache builder and Inspector, D request lifecycle/fixture/Oracle, Rust source call chain for match split and SWA locks.

## Completion

Mechanism validation, shared-prefix/fallback check, E/F short CPU pressure cells, evidence, commit/tag/push, and both required review files.

## Result

Mechanism checks passed. `touch_prefix` produced a native split at the selected SWA window boundary; exact window protection, Full/SWA ownership, shared path receipts, handoff, and cleanup were verified. E/F each completed 120/120 requests (sends 0–119); identity and prompt hashes matched, Full==joint==Oracle for all requests, and real joint_lru victims were captured beginning at send72. No incorrect hit, owner-map read failure, unpaired reference, protected-lock leak, or allocator byte-accounting error was observed. The compact old tree row markers differ from current owner-derived mappings and must not be treated as read mappings.

## Remaining

None within this Goal. Full 20-round and concurrent/GPU/production validation are outside scope.
