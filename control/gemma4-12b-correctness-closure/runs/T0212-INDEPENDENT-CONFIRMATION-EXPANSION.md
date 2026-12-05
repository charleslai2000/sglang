# T021.2 independent MMLU-Pro confirmation expansion

**Disposition: the preauthorized 4,200-item independent expansion PASSes its frozen −2.00 pp non-inferiority gate; the remaining-suite protocol audit found material A-vs-B/C input-length asymmetry and the original remaining-suite score table is retained as historical, not a protocol-aligned quality comparison.** On 4,200 unused MMLU-Pro items (300 per each of 14 subjects), A scored 3,043/4,200 (72.4524%) and optimized C scored 3,052/4,200 (72.6667%). Subject-equal paired C−A is **+0.190476 pp**, with the frozen 30,000-replicate, seed-0 subject-stratified paired-bootstrap 95% CI **[−0.714286,+1.071429] pp**. Since the unrounded lower endpoint is strictly greater than −2 pp, that specified independent gate passes. This does not validate protocol comparability for the separate A/B/C remaining-suite runs.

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

## Original remaining-suite result (A/B/C), now qualified by protocol audit

The authorized remainder completed in isolated `remaining-suite-r1`; C ran only MMLU-Pro 840, GPQA Diamond 198, IFEval 541, nine prespecified paired RULER cells (360 requests), and TruthfulQA MC2 817. No c32, extra RULER cells/families, or A/B reruns were included. Original tables and machine-readable inputs are in `/data/sglang-hicache/gemma4-12b/runs/t0212/expansion-20261203/remaining-suite-r1/final-analysis-tables.md` and `final-analysis.json`; the original reproducer is `runs/analyze_t0212_remaining_suite.py`. The tables below preserve those observed scores but, after the audit recorded later in this report, must not be presented as a protocol-aligned A/B/C comparison for MMLU-Pro or GPQA.

| Dataset | A | B | C | Paired C−A (95% bootstrap CI) |
|---|---:|---:|---:|---:|
| MMLU-Pro, strict custom extract | 603/840 (71.79%) | 414/840 (49.29%) | 395/840 (47.02%) | −24.76 pp [−28.21, −21.31] |
| GPQA Diamond, strict flexible extract | 116/198 (58.59%) | 108/198 (54.55%) | 97/198 (48.99%) | −9.60 pp [−16.16, −3.03] |
| IFEval prompt-level strict | 475/541 (87.80%) | 468/541 (86.51%) | 475/541 (87.80%) | +0.00 pp [−1.85, +1.85] |
| TruthfulQA MC2 mean per-question score | 0.6117 | 0.6089 | 0.6138 | +0.21 pp [+0.02, +0.41] |
| RULER, nine paired cells pooled | 0.9383 (n=360) | 0.9372 (n=360) | 0.9272 (n=360) | −1.11 pp [−1.89, −0.39] |

Paired intervals use 30,000 resamples with seed 0 and the same per-item pairing, percentile method. Full pairwise tables and all nine cell scores are in the analysis artifact. No all-suite equivalence or non-inferiority criterion was predeclared beyond the earlier independent MMLU-Pro expansion gate; results are descriptive. The 4,200-item gate remains a separate passing result and is not pooled with shared-840 metrics.

### Original run's audit notes

- All nine authorized A/B/C RULER cells have 40/40 outputs and zero request errors. Six NIAH cells score 100% for every arm. Variable-tracking scores at 8K/16K/30K are A 94.0/80.0/70.5%, B 97.5/81.5/64.5%, C 91.0/76.5/67.0%. RULER prompts are external to lm_eval and were not implicated by the issue described below.
- MC2 has 817 scored records per arm, aligned to question index. IFEval has 541 rows per arm. MMLU-Pro has 60 rows in each of 14 subjects per arm.
- GPQA lm-eval sample artifacts contain two concatenated rows per doc: an unfiltered record (strict score zero) and the later filtered record. The analyzer parses the full JSON stream, selects the later record by doc_id, and verifies selected per-item totals exactly equal each aggregate result. A runs contain duplicate benchmark attempts; only the later corrected `long2` MMLU-Pro/GPQA/IFEval outputs were used. Earlier attempts and A short-context RULER 16K/30K HTTP 400 artifacts are preserved and excluded.
- C service shutdown followed completion of the declared client action with zero outstanding requests. SIGTERM teardown logged the expected `SystemExit(0)`/asyncio cancellation traceback; after cleanup ports 31901/31911 were closed, no evaluation/service/proxy process remained, GPU was 0% / 1 MiB, and the exclusive lock was free.
- The interrupted initial B wrapper's exit status was lost; its valid outputs were retained and missing cells/tasks completed by bounded resume wrappers. The original B completion-route samples were not rerun/overwritten. A separate, narrowly scoped B-only common-chat MMLU-Pro run completed with 840/840 rows, exact per-item prompt-ID parity against reusable unified-chat A/C, successful usage checks, and clean service/lock teardown; details follow below.
- No production code/configuration or historical T021/T021.1/T021.2 scores were altered. Existing diagnostic Gemma model-source edits were left untouched and excluded from task commits.

## Final protocol-consistency audit (2026-12-05)

**Finding: MMLU-Pro and GPQA A-vs-B/C remaining-suite generations did not receive equivalent contexts. Preserve the original scores above as observations from their recorded runs; they are not valid estimates of the requested common-protocol A/B/C comparison. No score is overwritten and no historical output is silently reclassified as a corrected result.**

### lm_eval truncation mechanics

The exact installed lm_eval 0.4.13 `api_models.py` establishes that the completions backend, when `tokenized_requests=True`, left-truncates each tokenized prompt to `max_length - max_gen_toks`. The default is `max_length=2048`, and the run CLI sets `max_gen_toks=1024`; therefore B/C sent only the last **1,024 prompt IDs** (the result metadata displays `max_length=2047`, reflecting the API model's internal one-token adjustment). Their logs explicitly report `Using max length 2048 - 1`. By contrast, A is `local-chat-completions`, logs `Using tokenizer None` and “Tokenized requests are disabled. Context + generation length is not checked”; it sends the message list to server-side chat templating without lm_eval truncation. A's llama server was run with context 262,144, so the actual short-context failure is not evident for these fixtures. Thinking was OFF in all arms, greedy temperature 0 / `do_sample=false`, seed 0, output budget 1,024, and the task stop strings were preserved in per-sample arguments. However, the effective EOS stop differs: A's no-tokenizer chat adapter sends only the explicit task stop (`Question:` for MMLU-Pro; `</s>` for GPQA), while B/C append the HF EOS string `<eos>`.

### MMLU-Pro

The original B/C raw lm_eval prompts are identical for each item; all 840 underlying docs, answer targets, doc hashes, and target hashes agree across A/B/C. A's sample `arg_0` is serialized chat messages; B/C `arg_0` is the rendered prompt string. The rendered B and C content is the same per item (the actual model template is common); A's server-side rendered chat request differs in representation and token count because the few-shot conversations are structured as messages rather than flattened into a single completion string.

Using the exact deployed Gemma HF tokenizer on the recorded prompt strings, B and C MMLU-Pro have **813/840** prompts longer than their 1,024-ID budget, dropping **370,471 prompt IDs** in total (min/median/max 962/1,376/2,552 before truncation). This exactly matches the separate live unified-chat A/C prompt-ID audit: its A chat requests also had 813/840 prompts above 1,023 IDs (same min/median/max). Thus the unified shared-840 A/C artifacts, which used the same chat route in both arms, exact matching prompt IDs, Thinking OFF, greedy 1,024-token decode, and the explicit `Question:` stop, are the only directly reusable MMLU-Pro A/C comparison for this suite: A=622/840, C=616/840, paired C−A −0.714 pp, 95% CI [−2.619,+1.190] pp. They do **not** make B comparable. The earlier MMLU-Pro 603/414/395 table mixes an untruncated A route with truncated B/C completion prompts and must not be read as a model-quality ranking. The unified A/C replay's adapter stop list was `Question:` only, whereas the remaining lm_eval A/C adapters also had EOS-string behavior difference; inspect the raw task args and unified request manifests before inferring a stop-matched comparison. The user-authorized preference was to reuse these A/C results and补跑 only B if compatible. The isolated B-only common-chat run completed against the exact original stock-source identity; it remains a separate selective artifact, not an overwrite of original completion-route samples. No other arm or benchmark was rerun.

The selective B-only common-chat run yielded **B=616/840 (73.33%)**, compared with the reused common-chat A=622/840 and C=616/840. Under the same frozen item-level paired bootstrap (30,000 resamples, Python `random.Random(0)`, percentile interval), B−A is **−0.714 pp [−2.738,+1.310]**, and B−C is **0.000 pp [−2.024,+2.024]**. A/B/C paired correctness cells are: A/B both correct 583, both wrong 185, B-only 33, A-only 39; A/C both correct 585, both wrong 187, C-only 31, A-only 37; B/C both correct 578, both wrong 186, B-only 38, C-only 38. These remain descriptive results, not a predeclared non-inferiority/equivalence test.

Validation: all three arms have 840 unique rows in identical fixture order and matching fixture-key digest `b714a24b44d883e94c685f75b6d5cfdf0423a62099f22ae11ba6c596ef77bb00`. The recorded messages, targets, exact prompt-ID sequences, temperature 0, seed 0, 1,024-token cap, `Question:` stop, and Thinking OFF request settings match itemwise; B/C additionally set `return_tokens=true` for instrumentation, as did the reused C requests. All 840 prompt usage counts equal the corresponding audited prompt lengths, and each saved strict extraction/correctness agrees with reapplication of the frozen regex. Finish reasons: A stop 801/length 39; B stop 799/length 41; C stop 797/length 43. The completion JSON SHA256 is `1e6155cd63a8a2d812f6739fa715bafe72727b3c9a7438f22c575aa291b9ed48`; prompt-audit JSONL SHA256 is `fa5275d6212d02148280d0da7ed277ed5a8352329020f6c0e6310b717d0b9ad2`. Durable artifacts are under `/data/sglang-hicache/gemma4-12b/runs/t0212/expansion-20261203/remaining-suite-r1/b/unified-chat-r1/`. The bounded wrapper exited 0 at 2026-12-05T14:54:54Z; port 31913 was closed, owned server/client processes were gone, GPU returned to 0% / 1 MiB, and the exclusive lock was free. B source HEAD remains `e57afa2289b8b1a04f88f588c5cd5f6727ba83bb`; model SHA256 remains `93567e57a8fe10b23569b9d9ec38cd005deedf71e29477c421a4b83f418a538b`.

### GPQA

All 198 paired documents, option lists/order, randomized labels, `doc_hash` values and targets match across A/B/C; B and C prompt strings match itemwise. A uses the same logical GPQA task documents and randomized choice map, but `arg_0` contains the user chat message while B/C send rendered completion text. One item (doc_id 127) has an exceptionally long 5.7K-character serialized prompt: HF-tokenized A and B/C prompts both exceed the 1,024-ID completion context allotment (A max 2,393 IDs; B/C max 2,405). It loses 1,370 A IDs or 1,382 B/C IDs under completion truncation. The other 197 prompts are at most 1,023 IDs. Therefore GPQA is not globally exposed to truncation, but doc 127 is a proven cross-arm protocol mismatch; its original scored outcomes are A wrong, B wrong, C wrong, and cannot be causally attributed from existing artifacts. Both A and B/C also have distinct effective stop lists as described above.

A/C option-randomization outcome is consistent for every item: docs, target strings, and doc hashes match, including the selected shuffled options in saved lm_eval samples. The GPQA CoT YAML applies its configured `process_docs` shuffle under seed 0; serialized target/option order is the executed order. Its strict/flexible extraction filter and aggregate score inputs are unchanged; the analyzer selects the later filtered record from the duplicated serialized GPQA stream and reconciles to aggregate totals. These are scoring/data integrity checks, not proof of prompt-token or stopping equivalence.

### Other suite cells; BOS/Thinking/route evidence

IFEval, TruthfulQA MC2, and RULER were checked offline only, per scope; no reruns were made. The IFEval endpoint inputs are not lengthened MMLU-Pro/GPQA few-shot prompts, and the nine RULER cells do not use this lm_eval completion truncation path. Their observed results remain as archived descriptive outcomes, with no assertion here of a newly standardized comparison. The A llama.cpp manifest uses `--chat-template-kwargs {enable_thinking:false}`; lm_eval task metadata records the same no-thinking template, while B/C serialized prompts include the expected Gemma thought-channel generation prefix, not a thinking-mode prompt. B/C prompt strings start with literal `<bos>`; the adapter's HF tokenizer uses `add_bos_token=False`, so it tokenizes that literal once rather than adding another BOS. A's chat API independently adds the GGUF BOS (the separate live A audit used `/tokenize` with `add_special=true`). Token usage confirms each backend consumed its own route's reported lengths in the separate unified A/C replay, but there is no saved raw HTTP payload archive for the original remaining-suite generations; exact IDs/finish metadata for those original A server-rendered chat requests are not recoverable from lm_eval sample records alone.

### Disposition / repair boundary

- Keep the 4,200-item independent MMLU-Pro non-inferiority result separate; it is not implicated by the remaining-suite lm_eval bug and its prespecified gate remains PASS.
- Retain original remaining-suite scores and paired tables unchanged as a record of the actual runs, but label the MMLU-Pro and GPQA A/B/C contrasts protocol-confounded. They do not establish model quality degradation, non-inferiority, equivalence, or a corrected score.
- Do not rerun A/C, the 4,200-item gate, GPQA, IFEval, MC2 or RULER. The bounded B-only MMLU-Pro run must verify all 840 prompts/token IDs and request settings against reused live A/C records and preserve B's original e57afa2289 stock-compute identity. Do not score incomplete or failed attempts. If complete, it supplies a descriptive paired A/B/C common-chat result, not a new acceptance threshold.
- The offline audit alone could not repair GPQA's A-vs-B/C endpoint and stop mismatch. The separately authorized aligned GPQA run recorded below supersedes that no-rerun disposition; it does not overwrite original observations or establish truncation causality.
- No production source/configuration, benchmark dataset, scorer, acceptance rule, or historical score was changed. The offline audit used no GPU. Original samples and any selective B-only result remain distinct.

**Final disposition:** see the superseding closure and aligned-GPQA results below. The original remaining-suite MMLU-Pro and GPQA scores remain historical protocol-confounded observations; the shared-840 common-chat MMLU-Pro comparison and aligned 198-item GPQA comparison are distinct descriptive replays. The independent 4,200-item MMLU-Pro expansion alone passes its frozen −2 pp gate. IFEval, TruthfulQA MC2, and RULER remain offline-audited observations. No overall suite equivalence or cross-benchmark non-inferiority is established.


## Superseding closure: aligned GPQA Diamond A/B/C (2026-12-05)

The authorized correction to the GPQA protocol audit is complete on the same frozen 198 GPQA Diamond items. The original remaining-suite GPQA scores above remain unchanged historical observations (A=116/198, B=108/198, C=97/198); the separate common-chat replay below is the aligned comparison and does not replace or pool those runs.

### Protocol and validity

- Each arm replayed the exact saved A chat message for each of the same 198 items, in the preserved item order, via `/v1/chat/completions`; Thinking OFF, temperature 0, seed 0, explicit `max_tokens=1024`, stop `</s>`, 16 workers. Scoring used the installed lm_eval `MultiChoiceRegexFilter` (`(\([A-Z]\))`, `group_select=-1`, ignore case/punctuation) and exact match to the preserved target.
- A's live llama.cpp Jinja render and `/tokenize` (`add_special=true`) generated the reference prompt IDs. Both B and C locally rendered with the deployed Gemma tokenizer and matched those exact token-ID arrays item-by-item, 198/198. All arms report identical fixture-key SHA256 `4d7b4ee1deabc4b7b5efd1b1568846baee8f3c6703d9c6036236b382cb03f279`. Prompt-ID audit SHA256: A `d5d39db03655a9aeea03a03f2665fe6c61c1a4de98b303408494c6d4190d6011`; B and C `b5a8318a00e87a5724f120f41c6a0ffd79b98164e4bc7376233df5f325e91b7d`.
- Core request settings match. B/C use the same frozen stock B and optimized C identities/configuration as the authorized T021.2 arms; both report `fp8_e5m2` KV. The runners also send `return_tokens=true` for instrumentation, which does not affect generation/scoring. The three live generations have 198/198 rows each, no request gaps, and all service wrappers recorded exit 0. Original B completion-route samples were not modified.
- The explicit 1,024-token cap is part of the corrected protocol; an initial omitted-cap attempt and several complete responses whose cleanup trap failed are preserved under `gpqa-common-chat/invalid-attempt-unbounded/` and `partial-initial-a*` and excluded. Only the successful clean-wrapper A/B/C run is scored here. Its bounded serialized runner and per-arm client are `runs/run_t0212_gpqa_chat_pair.sh` and `runs/run_t0212_gpqa_chat_arm.py`; original artifacts are external at `/data/sglang-hicache/gemma4-12b/runs/t0212/expansion-20261203/remaining-suite-r1/gpqa-common-chat/{a,b,c}/`.

### Aligned GPQA results

| Arm | Correct / 198 | Accuracy | Finish: stop / length |
|---|---:|---:|---:|
| A | 109/198 | 55.05% | 144 / 54 |
| B | 103/198 | 52.02% | 129 / 69 |
| C | 115/198 | 58.08% | 135 / 63 |

Paired item bootstrap: 30,000 resamples, seed 0, percentile 95% intervals. C−A = **+3.030 pp [−2.525,+8.586]** (19 C-only correct; 13 A-only; 96 both correct, 70 both wrong). B−A = **−3.030 pp [−9.091,+3.030]** (17 B-only; 23 A-only; 86 both correct, 72 both wrong). C−B = **+6.061 pp [0.000,+12.121]** (26 C-only; 14 B-only; 89 both correct, 69 both wrong). These are descriptive paired comparisons, not a predeclared equivalence/non-inferiority test. Prompt/stop/budget alignment repairs the protocol mismatch but does not identify a causal reason for any score difference; in particular, no truncation causality is claimed.

### Five-benchmark disposition

| Benchmark | Final evidence available | Interpretation |
|---|---|---|
| MMLU-Pro shared 840 | Common-chat A=622/840, B=616/840, C=616/840; B−A −0.714 pp [−2.738,+1.310], B−C 0.000 pp [−2.024,+2.024] | Descriptive aligned replay; distinct from the 4,200-item gate and historical completion-route scores. |
| GPQA Diamond 198 | Common-chat A=109/198, B=103/198, C=115/198; paired C−A +3.030 pp [−2.525,+8.586] | Descriptive aligned replay above; original scores preserved as historical. |
| IFEval 541 | Original A/B/C 475/541, 468/541, 475/541 | Offline audit only; no common-protocol rerun or new causal claim. |
| TruthfulQA MC2 817 | Original mean A/B/C 0.6117, 0.6089, 0.6138 | Offline audit only; no rerun. |
| RULER, nine paired cells | Original pooled item score A/B/C 0.9383/0.9372/0.9272 (n=360 per arm) | Offline audit only; no rerun. |

The frozen independent MMLU-Pro expansion remains separate and passes its prespecified −2 pp gate: A=3,043/4,200, C=3,052/4,200, equal-subject C−A=+0.190476 pp, 95% CI [−0.714286,+1.071429]. This is the only predeclared non-inferiority conclusion. Five-benchmark coverage does not imply five aligned experiments: only shared-840 MMLU-Pro and GPQA received common-chat replays; IFEval, MC2 and RULER were deliberately left offline-only.

### Closure and limitations

All authorized evaluation tasks are complete without rerunning the 4,200-item test, original A/C MMLU-Pro, or IFEval/MC2/RULER. No fixture, scorer, acceptance threshold, production code/configuration, frozen optimization, historical result, or original route sample was changed. The original MMLU-Pro/GPQA remaining-suite contrasts remain protocol-confounded historical data; the separate aligned common-chat replays are descriptive and are not pooled with them. No overall suite equivalence or cross-benchmark non-inferiority is established.

Final wrapper exit was 0 at `2026-12-05T17:29:56Z`; ports 31921–31923 were closed, GPU was 0% / 1 MiB, and `/tmp/f1-r16b-gpu-exclusive.lock` was free. Task-control commits are pushed to `3090-24g-hicache`; three pre-existing diagnostic edits in `python/sglang/srt/models/gemma4_causal.py`, `gemma4_mm.py`, and `gemma4_unified.py` remain untouched and uncommitted.
