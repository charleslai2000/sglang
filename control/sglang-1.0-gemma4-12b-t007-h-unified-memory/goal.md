# T007-H — Native Unified Memory at the original KV byte budget

Status: COMPLETE — ACCEPTANCE FAIL (valid negative experiment)

## Objective

Using the frozen T007-G baseline and upstream SGLang v1.0.0 native Unified Memory allocator on CPU, determine whether Full/SWA sharing can preserve exact Oracle prefixes for the frozen E/F 40-client × 20-round fixture within 15,917,293,568 KV bytes.

## Authority and boundaries

Baseline `f0a98623e73149aea79d0cb5d03e5472ac0bff0f`, tag `t007-g-full-capacity-final`; upstream source `168f85b3a1d85935da845cef2dd7fdd777329db1`. CPU-only cache mechanism experiment. Preserve T007-F MRU suppression ON and all native lifecycle/eviction semantics. No GPU, service, L2/L3, M06 rerun, production algorithm/default changes, shared dependency changes, fixed Full/SWA split, or capacity search.

## Completion

Verified native allocator, arena, FP8 geometry and total byte budget; demonstrated real shared capacity, allocation, reclaim, mappings and allocator packing on CPU; validated exact two-round Oracle and conservation; executed independent E/F 800-request cold runs with strict fixture identity; recorded per-round results and direct first-miss evidence. Both E/F failed the exact-prefix acceptance under the original byte budget. Review files, commit/tag and remote synchronization are recorded at closeout.

## Result

- E: Oracle 9,533,447; Full 8,376,117; joint 4,615,687 (48.42% Oracle). First joint miss send559, round13.
- F: Oracle 9,727,247; Full 7,172,844; joint 617,352 (6.35% Oracle). First joint miss send75, round1.
- Runtime arena 15,911,919,616 bytes plus 5,373,952 fixed request-table bytes equals the 15,917,293,568-byte limit. Peak simultaneous allocation was 15,911,755,776 bytes in both conditions, within the arena. Native request release, allocator accounting, and captured mapping/ledger checks passed.
- Direct victim evidence attributes E's first miss to send558 Full-driven leaf/cascade eviction of the target path, and F's first miss to send74 native joint reclaim evicting the target Full+SWA branch. Unified byte sharing was active but did not preserve exact 20-round reuse.
- CPU serial fixture evidence does not establish GPU performance or concurrent Scheduler behavior and grants no production GO.
