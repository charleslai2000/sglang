# T004 — C-8 reuse and 600 TPS budget

Status: DONE (2026-12-15)  
Work area: research / offline evidence synthesis  

## Objective
Explain the measured ~50 output tok/s in the frozen Gemma4 12B C-8 workload and establish a quantitative, evidence-bounded budget toward 600 tok/s without changing runtime policy, capacity, scheduling, or defaults and without repeating the workload matrix.

## Inputs and method
Use frozen M06 C-8 L1/L2/L3 summaries and retained request logs from T003's matched C-8 pair; existing T015, T019.1/.2/.3, M02, M06, and T003 evidence; inspect current Rust prefix matching, SWA continuity, lock/eviction rules, restore path, and admission telemetry. Reconstruct prior-prompt reuse per client/round/RID by joining request input IDs to the fixture's unique hashes. No new GPU workload.

## Completion
- [x] Explain/recalculate throughput from total completion tokens and duration.
- [x] Give per-client/round/RID Oracle method and source-tier observed counts; separate unobservable per-RID M06 attribution from T003's request-level reconstruction.
- [x] Audit Rust matching/SWA, lock, eviction, restore and admission behavior; distinguish evidence from hypothesis.
- [x] Quantify an explicit 600 tok/s budget and avoid interpreting unlike workloads as matched comparisons.
- [x] Deliver one principal Markdown report under `/data/tmp/`; preserve reproducible selected full diff and hash there.
- [x] Commit and push only T004-owned repo records; retain unrelated worktree state and do not move tags.

## Result
See `/data/tmp/l3-async-prefetch-overlap-20261212/t003-c8-concurrency-20261214T224700Z/T004-600-TPS-CAUSAL-BUDGET-20261215.md`. Report uses M06 C-8's `204,800 completion tokens / 3,922.55 s = 52.21 tok/s`; T003 direct-off reproduces `204,800 / 3,737.88 s = 54.79 tok/s`. T003 per-RID reconstruction shows 9,533,440 theoretical reusable prior-prompt tokens across 800 requests but only 2,490,603 observed cached tokens in direct-off and 1,668,629 in direct-on; the offline Oracle is not evidence that all misses are recoverable from these configured tiers. M06 reported 3,589.43 aggregate extend-forward seconds and 177.42 decode-forward seconds, so eliminating prompt recomputation alone cannot account for the approximately 11.5× rate increase needed to reach 600 tok/s. No single root cause or credible route to 600 is established under the frozen workload/configuration; code/policy/capacity changes require new authority and qualification.

## Remaining
None for this analysis. Runtime performance target remains unsupported; no production recommendation or configuration change is made.
