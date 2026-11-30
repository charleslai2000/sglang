# T019.1 — L1 Cache Reuse Optimization

Status: DONE

## Work area

`control/gemma4-12b-qat-gguf-compact/`

## Objective

On baseline `a08a8afd60`, account token-level prefix reuse in the fixed c32 multiturn workload; compare upstream SWA retention/compute-lock PRs #26907 and #27210 with the local unified SWA tree; test SWA capacity 40,960 vs 45,056 and, if the pressure is confirmed, additional measured capacities while reporting the Full-pool trade. Preserve prior compute optimizations; do not touch L2/L3, attention kernels or GEMM. Acceptance requires fixed c32, original 40-client × 20-round C-8, and fully-hot c32 sustained cells.

## Inputs

- Baseline source: `a08a8afd60`.
- Model: `/data/sglang-hicache/gemma4-12b/model/`.
- Frozen 12B argv: `runs/argv-12b.txt`.
- Existing c32 request-metrics and T018.3 cell results.
- Upstream PR designs #26907 and #27210 (closed, not merged).

## Completion

1. Token-sequence oracle vs actual cache hits, with cold start, token mismatch, Full eviction, missing SWA window, and over-locking classified at the confidence supported by telemetry.
2. PR cross-check with local symbols and a justified no-port/port decision; no speculative mechanisms.
3. Same c32 workload at SWA 40,960 vs 45,056, with actual Full and SWA capacities recorded. Additional capacity points only as needed to find the throughput/reuse knee.
4. Acceptance results for fixed c32, 40×20 C-8, and fully-hot c32; document any workload-dependent capacity trade and deployment recommendation.
5. Reproduction scripts/report/task/plan/frontier updated; scoped commit pushed and source identity verified; no GPU/process/port/lock leak.

## Result so far

- CPU-only token-trie accounting on c32 × 4 rounds: 376,832 prompt tokens; oracle 221,190 (58.70%); SWA=40,960 actual 63,755 (16.92%), gap 41.8 pp, L1-only; request classification cold 27 / full 31 / none-but-oracle 66 / partial 4. At SWA=81,920, actual equals oracle (221,190), zero none-but-oracle requests.
- Controlled capacity sweep at baseline `a08a8afd60`: 40,960→249.33 TPS, 45,056→280.71, 57,344→338.02, 65,536→366.05, 73,728→412.96, 81,920→446.07. All c32 cells 128/128, zero failures. Full pool correspondingly 1,119,135→300,595 tokens. At 81,920, rounds 2–4 each hit full oracle; this closes the fixed c32 400–500 TPS target.
- PR audit: eviction suffix retention (#26907) is absent (`evict_component` drops full SWA node); fresh-leaf window splitting exists, but not for every existing node. #27210's arbitrary endpoint preparation is absent; `acquire_component_lock` increments whole-node refs before checking its window-size accumulation. No such mechanism has been ported; measured capacity alone closes the fixed c32 hit gap. Whether those mechanisms can retain the result with more Full capacity remains unproven.
- Long acceptance at SWA=81,920 completed: C-8 40×20 = 55.62 TPS, 800/800, 0 failures, actual cache 6.56% vs 90.39% token oracle, Full pool 300,595 and 9.12M evicted tokens; hot c32 32×20 = 59.89 TPS, 640/640, 0 failures, actual cache 14.59% vs 90.39% oracle, same Full pool and 6.86M evictions. These invalidate 81,920 as a general deployment setting despite its 4-round c32 result.
- Complete SWA=40,960 baseline for the same C-8 cell: **50.60 TPS**, 800/800, 0 failures, actual cache 1.10 % vs 90.39 % oracle, SWA pool exhausted (98 free of 40,993) with only 226,852 Full evictions. So 40,960 is SWA-bound and 81,920 is Full-bound; the working set does not fit between them. A superseded first attempt (655/800, 3,000 s wrapper timeout) is retained as evidence only.

## Remaining

None. Deployment recommendation: keep the production pool at 40,960. The 4-round c32 gain
(249.33 → 446.07 TPS at SWA=81,920) is real, but the long workloads stay far below their 90.4 %
token oracle at both points (C-8 1.10 % at 40,960, 6.56 % at 81,920; hot c32 14.59 % at 81,920) and
81,920 evicts 6.9–9.1 M Full tokens. A workload-class policy needs the L2/L3 paths that remain open
under T017/T010; it is not achievable by re-splitting 24 GB of L1.
