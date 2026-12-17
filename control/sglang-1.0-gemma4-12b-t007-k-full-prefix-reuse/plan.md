# Plan — T007-K

Status: ACTIVE

## Frozen contract

Baseline `f9d7b0a858b25350cdcfdbaddac192538e130d00` / `t007-j-adaptive-endpoint-protection-final`; upstream `168f85b3a1d85935da845cef2dd7fdd777329db1`. Preserve the J endpoint algorithm and original 15,917,293,568-byte budget, native Unified Memory + `joint_lru`, sparse CPU mmap, geometry, lifecycle, fixture and Oracle.

## Decisive work

Correct shared-capacity telemetry using actual window pool names and native joint admission/reclaim; keep request-level invariants but do a full protected-owner ledger scan once per round. Add small real-request P→D and D→P mode-switch checks. Run full E/F once each, retaining compact round summaries and bounded failure evidence.

## Current state

Runner changes are committed and pushed in `16659ce3dd`. Full-run allocation observation now reads `allocator.window_pool_names()`, queries native `ensure_capacity`, and records actual pool residency/reclaim bytes; it does not infer joint pressure from side-specific availability. Full protected-owner scans run once per round; per-request lock handoff, request ownership, byte budget and allocator checks remain active.

The real-request mode-switch checks passed using the E fixture's first client: P→D decisions were `conservative-dual`, `exact-previous-P`, `exact-previous-D`; D→P decisions were `conservative-dual`, `exact-previous-D`, `exact-previous-P`. All six requests had Full=joint=Oracle, owner mapping failures were zero, and cleanup returned records/protected counts to zero. Evidence: `/data/tmp/T007/T007-K-20261217/switches/switches-E.json`.

Offline review of J's existing send72 artifacts confirmed its demand map uses `window_1023` (E=1,280, F=1,025); the inherited `.get("swa", 0)` reports zero SWA shortfall and cannot describe shared-arena pressure. The old E event also records 820 Full-side estimated shortfall, but that is not used as a joint capacity verdict. K's observer uses actual named-pool demands and `ensure_capacity`; J was not rerun.

E full run is active from the frozen 800-row fixture at `/data/tmp/T007/T007-K-20261217/E/`; it uses original byte geometry and native cache path. Do not repeat J's 120-request runs or any earlier matrix. After E completes, inspect its process and artifacts before starting F.
