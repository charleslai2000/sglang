# T021.2 — Gemma4 12B MMLU-Pro final expansion acceptance

Status: DONE — independent expansion gate PASS; authorized remaining suite completed and analyzed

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

The authorized remaining suite is complete. Using only valid A/B artifacts and the C-only authorized run, MMLU-Pro strict scores are A 603/840, B 414/840, C 395/840; paired C−A −24.76 pp [−28.21,−21.31]. GPQA: A 116/198, B 108/198, C 97/198; paired C−A −9.60 pp [−16.16,−3.03]. IFEval prompt-level strict: A 475/541, B 468/541, C 475/541; C−A +0.00 pp [−1.85,+1.85]. MC2 mean per-question: A .6117, B .6089, C .6138; C−A +0.21 pp [+0.02,+0.41]. RULER: all nine authorized cells 40/40 per arm, zero request errors; pooled item score A .9383, B .9372, C .9272; C−A −1.11 pp [−1.89,−.39]. Paired percentile intervals use 30,000 resamples and seed 0. No all-suite equivalence/non-inferiority criterion was declared. Full tables, scoring provenance, exceptions and limitations: `runs/T0212-INDEPENDENT-CONFIRMATION-EXPANSION.md`; reproducible analyzer: `runs/analyze_t0212_remaining_suite.py`; raw data: `/data/sglang-hicache/gemma4-12b/runs/t0212/expansion-20261203/remaining-suite-r1/`.

C ran only the authorized 840 MMLU-Pro, 198 GPQA, 541 IFEval, 360 paired RULER, and 817 MC2 scope. A/B were not rerun. Earlier A duplicate attempts were excluded in favor of the later valid long2 outputs; invalid short-profile RULER requests remain preserved/excluded. The GPQA per-item scorer selects the later filtered record in the duplicated serialized sample stream and reconciles its totals to aggregate results. No production compute/configuration or historical scores were changed. C shutdown completed with zero outstanding requests; after cleanup services/ports were closed, GPU idle, lock free. Three pre-existing diagnostic Gemma edits were untouched and excluded from commits.

## Completion

- [x] Freeze 4,200-item independent fixture/protocol; run A and C; verify prompt/usage parity; compute frozen −2 pp gate (PASS).
- [x] Reuse completed A/B remainder outputs, run only authorized C scope, validate complete samples/errors, and close service/GPU/lock.
- [x] Produce complete paired A/B/C suite analysis and update report/control state.
- [ ] Commit and push task-owned changes, excluding pre-existing diagnostic source edits.
