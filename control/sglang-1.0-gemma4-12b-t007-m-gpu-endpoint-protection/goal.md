# T007-M — Native GPU Unified Memory with adaptive endpoint protection

Status: COMPLETE

## Objective

On the RTX 3090, prove the upstream Unified Memory + `joint_lru` path, add a
default-off production opt-in for the T007-J/K endpoint protection lifecycle,
and validate real Scheduler admission, model forwards, GPU KV reuse, and a
bounded pressure path.

## Frozen inputs and boundaries

Baseline `b6b9830fd62a5d10b336759f5d83a78b63519234`, branch
`v1.0-3090-gemma4`; upstream SGLang v1.0.0
`168f85b3a1d85935da845cef2dd7fdd777329db1`. Inherit T007-K's E/F serial
20-round CPU evidence and T007-L/R1 CPU concurrent/recompute findings without
rerunning them. GPU/real serving is authorized only for the small integration
and short pressure sequence defined in the user request. No full M06 matrix,
GPU capacity overrun, offload, L2/L3, or production-default change.

## Completion

Verify actual GPU sizing against the 15,917,293,568-byte ceiling; demonstrate
native Rust `joint_lru`; integrate a default-off, cache-instance-scoped
endpoint manager at real Scheduler admission and checkpoint/release boundaries;
compare cold and cached greedy outputs; run bounded actual-model E/F and
pressure requests; record any hard blocker. Freeze and push a commit/tag with
two review files and a concise evidence summary.
