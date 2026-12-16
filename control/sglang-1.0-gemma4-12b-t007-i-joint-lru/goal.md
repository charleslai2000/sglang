# T007-I — Native Unified Memory joint_lru at the original KV budget

Status: ACTIVE

## Objective

Using official SGLang v1.0.0 Unified Memory and its native `joint_lru` eviction walk, test exact Oracle prefix reuse on frozen E/F 40-client × 20-round CPU fixtures within 15,917,293,568 KV bytes. Resolve the T007-H SWA mapping observer anomaly against Band remaps and the actual match/read path.

## Authority and boundaries

Baseline `db930079c46c154c83c5a13b2e777c41e34f2486`, tag `t007-h-native-unified-memory-final`; upstream `168f85b3a1d85935da845cef2dd7fdd777329db1`. Reuse the T007-H native arena, lifecycle, fixtures, Oracle and Rust Inspector. Enable only upstream `joint_lru`; disable the ordinary-LRU-only MRU suppression. CPU only. Do not change production cache algorithms/defaults, shared dependencies, budget, fixture, or request semantics; no GPU/service/L2/L3/M06.

## Completion

Prove joint policy selection and actual Rust victim path or report fallback; reconcile every run with the frozen request identity and Oracle; complete E/F or preserve a concrete route blocker; quantify byte budget, reclaim, pack/move, hit and release state; trace H stale SWA references through physical remapping and the actual read source; publish two review files, freeze and push commit/tag.
