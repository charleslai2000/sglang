# Matched C-8 L2/L3 and overlap investigation

Run: `/data/tmp/l3-async-prefetch-overlap-20261212/runs/matched-c8-l2-l3-20261213T004500Z/`
Branch/source identity at launch: `v1.0-3090-gemma4`, task HEAD noted in `intent.txt`; isolated from the frozen M06 matrix. Driver task `bg_852bb4970e094f28` exited 0. Both arms used the accepted fixed C-8 fixture, FIFO order, 40 clients × 20 rounds, prompt length 1,024, output length 256, seed 42, rate 8, max parallel 64, and equal reported Full/SWA Host capacities (564,829 / 20,587 tokens). The L2 arm ran first, then L3. Both ended 800/800, zero client failures. Hash logger comparison by client and round found 800/800 identical prompts; exporter had 800 unique RIDs and all 800 request input hashes joined in each arm. The fixed M06 matrix was not rerun or modified.

## Cache residency outcome

Per-RID exporter source counts:

| Arm | Miss | Device source | Host source | Storage source | Full-prompt cached hits |
|---|---:|---:|---:|---:|---:|
| L2 | 668 | 21 | 111 (942,458 tokens) | 0 | 0 |
| L3 | 596 | 35 | 159 (1,220,183 tokens) | 10 (9,714 tokens) | 0 |

Neither arm supplies the requested full-prefix residency condition. In the strict shared-prompt contrast, only 8 prompts are L3-storage and not L2-Host (all 2,304 tokens); the reverse L2-Host/not-L3-storage subset has 109. The eight L3-storage contrast prompts had descriptive L3-minus-L2 TTFT deltas +2.38…+10.08 s (median +5.90 s) and e2e deltas +2.60…+36.17 s (median +8.66 s). Eight observations cannot support a causal tier effect, particularly with the opposite subset and full-prompt hits absent. The requested matched full-prefix L2-hit vs L3-only A/B was not achieved.

## Workload-wide client outcomes (descriptive only)

| Metric | L2 median / p90 | L3 median / p90 |
|---|---:|---:|
| TTFT (s) | 96.11 / 257.24 | 93.78 / 246.58 |
| TPOT (s/token) | 0.236 / 0.896 | 0.259 / 0.841 |
| End-to-end (s) | 166.11 / 373.82 | 202.22 / 423.74 |
| Output throughput (token/s) | 48.57 | 48.36 |

These are sequential workload summaries, not latency attribution or an L2-hit/L3-only performance result. L2's 111 Host-source requests and L3's 10 storage-source requests are small fractions of 800; most requests were misses. Cache hit rate is not a storage-tier-specific latency measure. Instrumentation overhead was not isolated against an otherwise identical tracing-off run, so no perturbation correction is claimed.

## Wait and trace evidence

L3's request exporter reported 47 nonzero `storage_prefetch_wait` values totaling 533.38 s, maximum 50.29 s. Twenty-two of those records had no reported cache-source tokens; the largest waits (up to 50.29 s) include such no-source requests. `storage_staging_wait` was zero for all 800. Thus the aggregate prefetch-wait field's semantic scope is unresolved and it is not evidence of hidden L3 wait, physical I/O duration, or GPU blocking.

The completed L3 server log contains 3,565 `l3_prefetch_start` and 3,565 `l3_query_host_ready` markers; 0 `l3_query_done`; 70 `l3_read_start` and 70 `l3_prefetch_io_complete`; 884 buffered Extent read records (`buffered=true`); 145 H2D submits and 169 H2D completion ACKs; and 13,920 forward wait-enqueue records. Admission markers are present (89). These are aggregate counts, not per-request proof of dependency completion. The pilot's explicit operation/event-identity joins prove trace linkage through dependency-wait enqueue for its two RIDs, but do not prove GPU overlap or completion. In this matched workload, the absent query-done event and lack of a complete per-RID/event join to actual dependent GPU completion leave the overlap question `NOT_VERIFIED`. Buffered Extent reads do not establish physical-media activity.

## Closeout / limitations

The bounded wrapper completed normally (`status.txt: DONE`, exit 0); services were reaped, candidate listeners/processes absent, and GPU returned to 1 MiB / 0%. Prompt identity, source counts, and request exporter coverage are verified. The experiment establishes that the matched C-8 fixture did not create a full-prefix L2 control or a substantial L3-only sample; it does **not** establish whether native L3 prefetch overlaps compute, quantify hidden wait, or measure a causal L3 performance penalty/benefit. A future test would need a validated way to produce and directly verify many full-prefix Host hits and L3-only restorations, plus a complete same-RID dependent-GPU-completion trace and tracing-off perturbation control. Do not rerun the frozen M06 matrix or reinterpret this run as an A/B.

Preserved inherited production diff SHA256: `32b1524c84fe97cf48e8fbbf370d5d82e51b2d094b37312325e9c8460c324744` at `/data/tmp/l3-async-prefetch-overlap-20261212/cd0e-to-rc2-production.diff`.
