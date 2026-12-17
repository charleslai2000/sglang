# Plan — T007-J

Status: ACTIVE

## Baseline and limits

Frozen at `041c15e7080a15c8f454229c91590558c8ccb31c` / `t007-i-native-joint-lru-final`. Keep original 15,917,293,568-byte budget, native Unified Memory + `joint_lru`, page 1, SWA window 1,023, chunk 2,048, decode retirement interval 128, and frozen E/F fixture/Oracle. Reuse the T007-I runner and D lifecycle by import.

## Decisive frontier

Implement an experiment-only manager whose decisions depend solely on real matched token path, Full/joint lengths, endpoint metadata and Rust node identity. Split a window's left edge through `touch_prefix` only when absent; lock Full path and precisely bounded SWA window with native `TreeLock` receipts; acquire replacement protection before releasing prior receipts. First validate E/F single-stream mechanisms, shared-prefix receipt behavior, and a safe partial-match fallback. Only then run up to send119 in each cold cell, stopping on the first deterministic Oracle failure after capturing its direct cause.

## Current state

Reconnaissance confirms the upstream `touch_prefix` invokes Rust `match_prefix`, whose helper performs `split_node_` on partial-node matches; `split_node_` redistributes Full/SWA values and component lock state. `UnifiedRadixCache.lock/unlock` exposes paired native receipts, and SWA lock walks by node key length until the configured window is covered. T007-I's Python environment is `/home/ubuntu/venvs/sglang-3090/bin/python` with frozen PYTHONPATH and LD_LIBRARY_PATH; system python lacks torch and is not suitable.

## Remaining

Implement the imported-driver experiment, validate A, run bounded E/F short cells, capture evidence, and freeze/push only this Goal's files.
