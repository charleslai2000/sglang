# T007-H — Native Unified Memory at the original KV byte budget

Status: ACTIVE

## Objective

Using the frozen T007-G baseline and upstream SGLang v1.0.0 native Unified Memory allocator on CPU, determine whether Full/SWA sharing can preserve exact Oracle prefixes for the frozen E/F 40-client × 20-round fixture within 15,917,293,568 KV bytes.

## Authority and boundaries

Baseline `f0a98623e73149aea79d0cb5d03e5472ac0bff0f`, tag `t007-g-full-capacity-final`; upstream source `168f85b3a1d85935da845cef2dd7fdd777329db1`. CPU-only cache mechanism experiment. Preserve T007-F MRU suppression ON and all native lifecycle/eviction semantics. No GPU, service, L2/L3, M06 rerun, production algorithm/default changes, shared dependency changes, fixed Full/SWA split, or capacity search.

## Completion

Verify native allocator, arena, FP8 geometry and total byte budget; demonstrate real shared capacity, allocation, reclaim, mapping and compaction on CPU; validate exact two-round Oracle and conservation; execute independent E/F 800-request cold runs with strict fixture identity; report per-round results and direct first-miss evidence; publish the two compact review files, freeze commit/tag, and verify remote synchronization.
