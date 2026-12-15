# T003 — C-8 concurrency A/B for Extent SWA direct reads

Status: DONE

## Work area
`/data/tmp/l3-async-prefetch-overlap-20261212/t003-c8-concurrency-20261214T224700Z/`; this task file records durable control state only.

## Objective
Using frozen T002 source (`846e29d2c6d77064e248be586574671d47d8cd07` plus descendants that preserve the exact T002 implementation), compare M06 C-8 L1+L2+Extent serving with `SGLANG_HICACHE_EXTENT_DIRECT_SWA_READ=0` and `=1`. Determine whether the direct-read optimization materially improves concurrent C-8 results without changing other behavior.

## Inputs and frozen protocol
- Exact M06 configuration and C-8 fixture: 40 clients × 20 rounds, 1,024/256 tokens, seed 42, Poisson request rate 8/s, max parallel 64, fixed ordered history, FIFO ready queue.
- Same model, tokenizer, dataset, binaries, operators, CLI, host/device capacities and Extent settings as M06 `c8-l3`. Same model/runtime setup in both arms; only the feature environment value differs.
- Independent empty Extent namespace for each condition; fresh service per arm; no reusing a populated persisted cache. No L1-only/M06 rerun, capacity/policy/schedule/algorithm change, high-overhead trace, or physical-media inference.
- Preserve request-level metrics, ordered request-hash fixtures, relevant service logs, Extent counters/IO activity, GPU observations, identities and runtime resource cleanup.
- GPU lock `/tmp/f1-r16b-gpu-exclusive.lock`; port 31690. Follow bounded-workload and cleanup rules.

## Completion
- Verify frozen source/model/operator identity and preflight; run both clean-cache arms with identical arguments and request hashes.
- Record success/failures, throughput and latency distributions, tier source/hit counters, direct-SWA dispatch evidence, GPU/Extent activity, and bottleneck/limitations; compare paired results honestly without extrapolating from single-request T002 TTFT.
- Store raw evidence and review diff/material under `/data/tmp/`; clean only this task's regenerable stores. Update plan/frontier and this task. Commit/push only T003-owned durable report/task changes if appropriate; preserve all unrelated work.

## Result
Completed as a **descriptive, traced single pair**; no concurrent-workload improvement was demonstrated.

- Run root: `/data/tmp/l3-async-prefetch-overlap-20261212/t003-c8-concurrency-20261214T224700Z/`, arms `arms/A-direct-off/` and `arms/B-direct-on/`. Both report `status=DONE`, `bench_rc=0`, 800/800 requests, zero failures, and successful drain/cleanup. Both used `v1.0-3090-gemma4`, source HEAD `250fefd80e64ae091cdefa8eff330e0d5dabb10c`, fresh Extent namespaces and the same frozen C-8 invocation; intent files record only `SGLANG_HICACHE_EXTENT_DIRECT_SWA_READ=0` (A) versus `=1` (B).
- Prompt-hash logs in each arm match the frozen M06 C-8 fixture exactly for all 800 ordered requests; fixture `hashes.jsonl` SHA-256 `6b903b8f1780cb597b5399c920a8a5a829617997360efd0f94befe229bd5334f`.
- Summary metrics (A→B): request throughput 0.2140→0.1963 req/s (−8.28%); input 2,821.70→2,588.13 tok/s (−8.28%); output 54.79→50.25 tok/s (−8.28%). Average/median latency 183.54/172.11→198.68/189.09 s; average/p50/p90 TTFT 77.46/67.37/151.62→114.09/94.66/246.66 s. Average TPOT decreased 0.4160→0.3317 s. Cache-hit rate differed: 0.2361→0.1582. These one-pair observed differences are descriptive, not causal estimates; lower TPOT does not offset lower throughput and worse latency/TTFT in this run.
- `SGLANG_HICACHE_EXTENT_IO_TRACE=1` was active in both arms, contrary to the plan to disable extra tracing. The logs contain P3 batch-level Extent events (12,747 total A; 13,774 total B; 61 vs 83 SWA read records), but those records do not identify direct-vs-staging dispatch. Thus B's env setting is verified, but optimized-path dispatch in this serving run is **NOT VERIFIED**. Event counts are not used as dispatch or performance proof.
- Additional interpretive limitations: one pair only; cache-hit rates and resulting tier-source distributions differ; tracing may perturb timing; no physical-media inference. The T002 production-process dispatch/hash audit and single-request performance evidence remain separate evidence and do not establish dispatch or a concurrent C-8 benefit here.
- Raw `summary.json`, `perf.jsonl`, hashes, request metrics, server/Extent logs, metric snapshots, GPU observations, and drain/stop records are retained in each arm directory. Wrappers recorded successful cleanup (drain 36 s A/37 s B); port 31690 is unbound, service processes reaped, GPU returned to 1 MiB/0%, and exclusive lock released. No production code or tags changed.

## Remaining
None. T001 remains sealed COMPLETE WITH LIMITATIONS; T002 remains DONE and its default-off policy is unchanged. T003 does not establish a C-8 direct-read benefit, nor does it revise T001's unverified overlap/causality/trace-perturbation conclusions.
