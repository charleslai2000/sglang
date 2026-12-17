# Plan — T007-K

Status: COMPLETE

## Frozen contract

Baseline `f9d7b0a858b25350cdcfdbaddac192538e130d00` / `t007-j-adaptive-endpoint-protection-final`; upstream `168f85b3a1d85935da845cef2dd7fdd777329db1`. Preserve the J endpoint algorithm, original 15,917,293,568-byte budget, native Unified Memory + `joint_lru`, sparse CPU mmap, geometry, lifecycle, fixture and Oracle.

## Result

The reused J runner now supports a full phase and compact per-round audit. Capacity telemetry uses actual allocator window-pool names, native joint demand/admission and measured reclaim; it does not add separate Full/SWA availability estimates. Request-level receipt, ownership, byte-budget and allocator checks remain active, with full protected-owner scans once per round.

Both real-request mode-switch checks passed. P→D and D→P each followed conservative-dual then exact endpoint matching; all six requests matched independent Oracle, Full and joint lengths, mapping errors were zero, and final protection cleanup returned records and protected counts to zero.

E and F each completed 800/800 frozen requests with exact identity/hash verification and Full=joint=Oracle on every request. Totals were 9,533,447 and 9,727,247 respectively. The arena remained 15,911,919,616 B (15,917,293,568 B including fixed request table); maximum request use was 15,911,755,776 B. Both runs had zero ordinary reclaim fallbacks, mapping failures, allocator accounting errors or final lock/record leaks. At E send72 native joint reclaim recovered 1,275 Full and 1,275 SWA units; at F send72 it recovered 1,314 SWA units. No request failed.

Stable one-endpoint SWA protection was 40,920 unique rows. Maximum observed handoff was 52,142 rows; final-round protection was Full/SWA 1,013,753/40,920 (E) and 1,023,953/40,920 (F), with 40 records before cleanup. Unknown-mode fallback can retain unmatched records if repeatedly exercised; the frozen E/F workload did not accumulate beyond 40.

Compact evidence and full round tables: `/cache/tmp/sglang-1.0/review-evidence-<final-commit>.txt`. Raw JSON/logs and hashes: `/data/tmp/T007/T007-K-20261217/`. Final CPU serial fixture result is not GPU, concurrent Scheduler or production acceptance.
