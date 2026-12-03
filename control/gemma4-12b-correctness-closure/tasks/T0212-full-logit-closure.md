# T021.2 — Gemma4 12B MMLU-Pro final expansion acceptance

Status: ACTIVE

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

Pending; the frozen expansion fixture and protocol must be prepared before any inference request.

## Remaining

- [ ] Freeze deterministic 4,200-case fixture and analysis protocol, audit duplicates/exclusions and hash all frozen inputs.
- [ ] Run A and C serialized under the designated GPU lock with bounded wrappers and full cleanup.
- [ ] Validate prompt parity, frozen compute/hook status, complete output and scoring coverage.
- [ ] Compute stratified paired acceptance; if PASS run remaining suite, otherwise final NO-GO.
- [ ] Update report/control state, commit and push.
