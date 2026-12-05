# T021.2 independent MMLU-Pro confirmation expansion

**Disposition: the preauthorized expansion PASSes the frozen −2.00 pp non-inferiority gate.** On 4,200 unused MMLU-Pro items (300 per each of 14 subjects), A scored 3,043/4,200 (72.4524%) and optimized C scored 3,052/4,200 (72.6667%). Subject-equal paired C−A is **+0.190476 pp**, with the frozen 30,000-replicate, seed-0 subject-stratified paired-bootstrap 95% CI **[−0.714286,+1.071429] pp**. Since the unrounded lower endpoint is strictly greater than −2 pp, this result meets the predeclared gate. It authorizes running the remaining fixed T021 suite under its existing design; the suite has not yet been run as part of this reopened task.

This is evidence of non-inferiority for this specified independent expansion and scorer, not equivalence, bit-exactness, or a revision of historical evidence. Keep separate the prior official-route replay (A=626/840, C=609/840, C−A=−2.024 pp, 95% CI [−4.167,0.000] pp), unified shared-840 replay (A=622/840, C=616/840, C−A=−0.714 pp, 95% CI [−2.619,+1.190] pp), and historical T021 A=610/840, C=393/840. No historical sample or score was overwritten or pooled.

## Frozen protocol and comparability

The fixture contains 4,200 unique official test rows, 300 per each of 14 subjects, excluding every shared-840 ID; its selection used seed `20261203` without looking at A/C outcomes. Fixture SHA256: `fc4b4789836823ae0c053ae82f89f7676282e52be7ff46370c86db07ec198be9`. The already frozen analysis protocol SHA256 is `ee4e9eb4b38b17ce651a8d09a4c2a1ab2539e0d9b2c4b0153dd1bedb6da9b407`. Scoring uses the exact case-sensitive strict regex `answer is \\(?([ABCDEFGHIJ])\\)?`, equal subject weighting, paired within-subject resampling (30,000 replicates, seed 0), and the percentile interval. No pooling with shared-840 was performed.

Both arms used identical five-shot histories and fixture order, independent live prompt rendering/tokenization, thinking OFF, concurrency 8, greedy temperature 0, seed 0, max 1,024 tokens, and stop `Question:`. A used llama.cpp's live chat template and `/tokenize` with `add_special=true`. C used its live Gemma chat-template rendering with the exact deployed local Gemma tokenizer; this was needed because this SGLang branch's `/v1/tokenize` response fails JSON serialization on Gemma token IDs above signed 64-bit. C's HF tokenizer was configured with the server-restored Gemma default `add_bos_token=True`; one duplicate tokenizer BOS caused by a literal `<bos>` substring in query text was corrected before the final run. The resulting A/C prompt-ID sequences match item-by-item **4,200/4,200**, and each arm's response prompt-token usage matches its own audit **4,200/4,200**. Fixture key/order digest: `75812682bb33bf09002810bc93f332786c0618328a654dc237f3d84f536560c8`.

Exact Q4_0 model identity SHA256 remains `93567e57a8fe10b23569b9d9ec38cd005deedf71e29477c421a4b83f418a538b`. Runs serialized on the required exclusive GPU lock, A before C; both wrappers exited 0 and cleaned up. No server process or port remained; GPU was 0% utilization / 1 MiB after cleanup. No production compute edit was made and the frozen C optimization configuration was preserved. Three pre-existing diagnostic source edits remain excluded and untouched.

## Paired outcomes

| Paired classification | Items |
|---|---:|
| A-only correct | 179 |
| C-only correct | 187 |
| Both correct | 2,864 |
| Both wrong | 970 |

Per-subject scores, counts, interval inputs and run manifests are in `paired-analysis.json` under `/data/sglang-hicache/gemma4-12b/runs/t0212/expansion-20261203/`. Full outputs remain durable there: `a-generate-bosfix2/generate.json` (SHA256 `30a770db6e253db07ae62bc8a8f92554b1cf913c07fa121896e6d9f6da592ed0`) and `c-generate-bosfix2/generate.json` (SHA256 `8a1cbfccb6673b21d18b47b8a3972edcce02ad21c8f7b8c52a3bef35f478d665`). The independent experiment closeout is `independent-confirmation-result.md` in the same directory. Earlier failed setup attempts remain preserved, were excluded from scoring, and are described in that record.

## Remaining fixed-suite result (A/B/C)

The authorized remainder completed in isolated `remaining-suite-r1`; C ran only MMLU-Pro 840, GPQA Diamond 198, IFEval 541, nine prespecified paired RULER cells (360 requests), and TruthfulQA MC2 817. No c32, extra RULER cells/families, or A/B reruns were included. Final report tables and machine-readable inputs are in `/data/sglang-hicache/gemma4-12b/runs/t0212/expansion-20261203/remaining-suite-r1/final-analysis-tables.md` and `final-analysis.json`; reproducer: `runs/analyze_t0212_remaining_suite.py`.

| Dataset | A | B | C | Paired C−A (95% bootstrap CI) |
|---|---:|---:|---:|---:|
| MMLU-Pro, strict custom extract | 603/840 (71.79%) | 414/840 (49.29%) | 395/840 (47.02%) | −24.76 pp [−28.21, −21.31] |
| GPQA Diamond, strict flexible extract | 116/198 (58.59%) | 108/198 (54.55%) | 97/198 (48.99%) | −9.60 pp [−16.16, −3.03] |
| IFEval prompt-level strict | 475/541 (87.80%) | 468/541 (86.51%) | 475/541 (87.80%) | +0.00 pp [−1.85, +1.85] |
| TruthfulQA MC2 mean per-question score | 0.6117 | 0.6089 | 0.6138 | +0.21 pp [+0.02, +0.41] |
| RULER, nine paired cells pooled | 0.9383 (n=360) | 0.9372 (n=360) | 0.9272 (n=360) | −1.11 pp [−1.89, −0.39] |

Paired intervals use 30,000 resamples with seed 0 and the same per-item pairing, percentile method. Full pairwise tables and all nine cell scores are in the analysis artifact. No all-suite equivalence or non-inferiority criterion was predeclared beyond the earlier independent MMLU-Pro expansion gate; results are descriptive. The 4,200-item gate remains a separate passing result and is not pooled with shared-840 metrics.

### Audits and limitations

- All nine authorized A/B/C RULER cells have 40/40 outputs and zero request errors. Six NIAH cells score 100% for every arm. Variable-tracking scores at 8K/16K/30K are A 94.0/80.0/70.5%, B 97.5/81.5/64.5%, C 91.0/76.5/67.0%.
- MC2 has 817 scored records per arm, aligned to question index. IFEval has 541 rows per arm. MMLU-Pro has 60 rows in each of 14 subjects per arm.
- GPQA lm-eval sample artifacts contain two concatenated rows per doc: an unfiltered record (strict score zero) and the later filtered record. The analyzer parses the full JSON stream, selects the later record by doc_id, and verifies selected per-item totals exactly equal each aggregate result. A runs contain duplicate benchmark attempts; only the later corrected `long2` MMLU-Pro/GPQA/IFEval outputs were used. Earlier attempts and A short-context RULER 16K/30K HTTP 400 artifacts are preserved and excluded.
- C service shutdown followed completion of the declared client action with zero outstanding requests. SIGTERM teardown logged the expected `SystemExit(0)`/asyncio cancellation traceback; after cleanup ports 31901/31911 were closed, no evaluation/service/proxy process remained, GPU was 0% / 1 MiB, and the exclusive lock was free.
- The interrupted initial B wrapper's exit status was lost; its valid outputs were retained and missing cells/tasks completed by bounded resume wrappers. No A or B workload was rerun after completion. The old A/B-only interim table is superseded by the complete paired analysis; raw attempts remain unchanged.
- No production code/configuration or historical T021/T021.1/T021.2 scores were altered. Existing diagnostic Gemma model-source edits were left untouched and excluded from task commits.

**Disposition:** the full fixed suite is now complete and documented; the independent −2 pp expansion gate passes, while the separate shared-840 MMLU-Pro suite scores show substantial A–C gap. Do not call this cross-benchmark equivalence. Preserve frozen production computation and historical evidence.
