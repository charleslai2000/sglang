# T021.2 — Gemma4 12B MMLU-Pro final expansion acceptance

Status: DONE — independent expansion gate PASS; protocol audit and authorized aligned GPQA supplement complete

## Work area

`control/gemma4-12b-correctness-closure/`; durable experiment directory `/data/sglang-hicache/gemma4-12b/runs/t0212/expansion-20261203/`.

## Objective

Run the preauthorized uncertainty-resolution sample expansion for the frozen A vs optimized C comparison. Independently sample 300 previously unused official MMLU-Pro test items per subject using seed 20261203 (4,200 total), freeze fixture and analysis before inference, independently verify each arm's runtime-rendered prompt and token IDs, verify frozen computation and inactive diagnostics, then calculate the subject-equal paired strict-accuracy difference and subject-stratified paired bootstrap CI. Do not blend shared-840 into the confirmatory acceptance statistic. If CI lower bound is not strictly above −2 pp, stop with NO-GO and do not run remaining benchmarks. If it is strictly above −2 pp, continue the remaining fixed T021 suite unchanged.

## Inputs

Frozen source `9cc7b886cb`, tag `gemma4-12b-3090-l1-v1.0`; model `/data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf`, SHA256 `93567e57a8fe10b23569b9d9ec38cd005deedf71e29477c421a4b83f418a538b`; official cached `TIGER-Lab/MMLU-Pro` test split fingerprint `b189ec765aa7ed75c8acfea42df31fdae71f97be`; T021.2 unified chat harness and scoring rule in the existing final report. Prior CI is inconclusive against the −2 pp margin; the user has explicitly reopened this same acceptance task for the expansion.

## Completion

1. Pre-freeze and hash a subject-stratified fixture of exactly 300 items/subject, excluding all 60 shared-840 items/subject. Selection is deterministic from RNG seed 20261203, without looking at A/C scores. Record split fingerprint, exclusions, per-subject counts and fixture-key digest.
2. Freeze analysis protocol before generation: equal weight across 14 subjects; paired per-item strict correctness difference; 30,000 bootstrap replicates with seed 0, resampling paired items within subject and averaging the 14 subject-level differences; report 95% percentile CI. Non-inferiority passes only if lower CI endpoint is strictly greater than −2.00 pp.
3. Use saved official chat histories with identical messages/order/request body policy on A and C, thinking OFF, workers=8, greedy temperature=0, seed=0, max_tokens=1024, stop `Question:`, and unchanged strict case-sensitive extraction `answer is \\(?([ABCDEFGHIJ])\\)?`. Do not use prior saved prompt IDs as a proof of parity.
4. Independently render/tokenize chat histories via each live server/template stack and persist actual token arrays. Verify token-ID equality itemwise and ensure response prompt-token usage agrees with each arm's own audit. Verify process argv/environment/server identity pins frozen A/C paths and no T0212 diagnostic capture hooks are active; no production compute edits.
5. Report total and per-subject accuracy, paired delta/CI, A-only and C-only discordances, execution/cleanup results. Remaining suite is conditional on the expansion passing.
6. Update the single T021.2 report, task, plan and frontier; commit/push task-owned files and entire responsible experiment directory. Preserve historical T021/T021.1/T021.2 run outputs; do not overwrite them.

## Result

The frozen 4,200-item independent expansion completed. A=3,043/4,200 (72.4524%); C=3,052/4,200 (72.6667%); equal-subject paired C−A=+0.190476 pp, 95% stratified paired bootstrap CI [−0.714286,+1.071429] pp (30,000 replicates, seed 0). The lower endpoint is strictly greater than −2.00 pp; the prespecified gate PASSes. A/C live prompt IDs match 4,200/4,200 and both usage-token audits match 4,200/4,200. This remains independent evidence, not equivalence; historical T021 and prior shared-840 results remain distinct.

The original authorized remainder is complete and preserved. Its MMLU-Pro A/B/C and GPQA A/B/C contrasts are protocol-confounded observations, not common-protocol quality estimates. The separately authorized aligned replays are: MMLU-Pro shared-840 common-chat A/B/C 622/840, 616/840, 616/840 (B−A −0.714 pp [−2.738,+1.310], B−C 0.000 pp [−2.024,+2.024]); GPQA common-chat on the same fixed 198 items A/B/C 109/198, 103/198, 115/198 (C−A +3.030 pp [−2.525,+8.586], B−A −3.030 pp [−9.091,+3.030], C−B +6.061 pp [0.000,+12.121]). Each aligned arm matched prompt IDs itemwise; the GPQA explicit budget, stop, route, concurrency, and scorer are recorded in the report. IFEval prompt-level strict remains 475/541, 468/541, 475/541; MC2 means .6117, .6089, .6138; RULER pooled scores .9383, .9372, .9272 (n=360 each); those three benchmarks were audited offline only and not rerun. Paired aligned intervals use 30,000 resamples and seed 0. No all-suite equivalence/non-inferiority criterion was declared. Full tables, scoring provenance, exceptions and limitations: `runs/T0212-INDEPENDENT-CONFIRMATION-EXPANSION.md`; reproducible analyzer: `runs/analyze_t0212_remaining_suite.py`; raw data: `/data/sglang-hicache/gemma4-12b/runs/t0212/expansion-20261203/remaining-suite-r1/`.

C ran only the authorized 840 MMLU-Pro, 198 GPQA, 541 IFEval, 360 paired RULER, and 817 MC2 scope. A/B were not rerun. Earlier A duplicate attempts were excluded in favor of the later valid long2 outputs; invalid short-profile RULER requests remain preserved/excluded. The GPQA per-item scorer selects the later filtered record in the duplicated serialized sample stream and reconciles its totals to aggregate results. No production compute/configuration or historical scores were changed. C shutdown completed with zero outstanding requests; after cleanup services/ports were closed, GPU idle, lock free. Three pre-existing diagnostic Gemma edits were untouched and excluded from commits.

## Completion

- [x] Freeze 4,200-item independent fixture/protocol; run A and C; verify prompt/usage parity; compute frozen −2 pp gate (PASS).
- [x] Reuse completed A/B remainder outputs, run only authorized C scope, validate complete samples/errors, and close service/GPU/lock.
- [x] Produce complete paired A/B/C suite analysis and update report/control state.
- [x] Update the consolidated report, task state and commit/push task-owned controls and report; leave pre-existing diagnostic source edits excluded.
