# T021.2 residual protocol and correctness diagnosis

**Disposition: NO-GO for quality acceptance.** This report consolidates the official-route paired replay, a unified chat-route shared-840 comparison, aligned native controls, prompt/parameter audit, and the per-item classification of all 79 official strict A/C disagreements. Neither the unified paired 95% CI nor the protocol-corrected official-route CI clears the prespecified −2 pp non-inferiority margin. No reproducible compute defect was demonstrated; frozen production compute is unchanged. This does not replace or alter T021/T021.1 historical results.

## Executive result

The protocol-corrected official lm-eval 0.4.13 MMLU-Pro replay used the same 840 question/option/answer documents in both arms. A scored **626/840 (74.52%)** and C scored **609/840 (72.50%)**. Paired C−A is **−2.024 percentage points**; deterministic paired bootstrap (30,000 draws, seed 0) 95% CI **[−4.167, 0.000] pp**. The lower bound does not clear the prespecified −2 pp non-inferiority margin.

A separate common `/v1/chat/completions` replay then matched the actual prompt token IDs, order, concurrency (8), temperature, seed, 1,024-token limit, `Question:` stop, and thinking-OFF setting across the 840 cases. A scored **622/840 (74.05%)**; frozen optimized C scored **616/840 (73.33%)**. Paired C−A is **−0.714 pp**, paired bootstrap (30,000 draws, seed 0) 95% CI **[−2.619, +1.190] pp**, with 37 A-only versus 31 C-only correct and exact two-sided McNemar p=0.545. The lower CI bound is below −2 pp, so non-inferiority is **not** established. The CI includes zero; this is not evidence of equivalence. The decision is **NO-GO** under the prespecified acceptance rule; do not expand the remaining benchmark suite absent a compute fix or a changed authorized protocol.

The common chat-route comparison removes the prior transport/stop/concurrency mismatch but does not establish identical engine computation. Both arms consumed identical prompt IDs on all 840 items and server-reported prompt-token usage matched the audit in every response. Histories, output text, finish reasons and official strict scoring are retained. The API responses did not retain raw generated token IDs; C supplied `reasoning_content`, while strict scoring used the same returned `message.content` field for both arms. Exact runtime differences beyond the explicitly matched request controls remain possible. Exact two-sided McNemar tests are descriptive and do not substitute for non-inferiority.

Historical T021 scores remain **A 610/840, C 393/840** and are unchanged. The corrected replay is a distinct T021.2 measurement. No production compute defect has been demonstrated, so no FP32/source RCA or production kernel/model change is justified. The residual official-route gap remains unexplained.

## Scope, identity, and unchanged conditions

- Model: `/data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf`, SHA256 `93567e57a8fe10b23569b9d9ec38cd005deedf71e29477c421a4b83f418a538b`.
- Frozen optimized C source: `9cc7b886cb` (`gemma4-12b-3090-l1-v1.0`); no production compute changes in this experiment.
- Shared fixture: 840 items, 60 per each of 14 subjects, same underlying question/options/answer and targets in A and C.
- Task YAML and strict case-sensitive extraction unchanged: `answer is \(?([ABCDEFGHIJ])\)?`; 5-shot MMLU-Pro, greedy `temperature=0`, `do_sample=false`, `max_gen_toks=1024`, `batch_size=1`, seed 0.
- A official route: lm-eval `local-chat-completions`, server-side Jinja, `/v1/chat/completions`, concurrency 8. Adapter effective stop is `Question:` only: it has no tokenizer/EOS string (`tokenizer=None`).
- C official route: lm-eval `local-completions`, HF-tokenized prompts, `/v1/completions`, singleton token-array unwrapped by the existing proxy, concurrency 16. Effective stops are `Question:` and tokenizer EOS string `<eos>`. For the corrected replay only C's `max_length` changed from 2048 to 4096; the largest shared prompt is 2552 IDs and the corrected capacity permits 3071 prompt IDs alongside the 1024-token output budget.
- C keeps production FP8 E5M2 KV and frozen L1 configuration. No prompt, fixture, scorer, historical T021 sample, or score was changed.

The 840 saved C lm-eval prompt strings were independently re-encoded with the same HF tokenizer and matched the exact prompt ID arrays in the native full-context C run **840/840**. Thus token IDs themselves are verified equal for this join; the native run still differs in endpoint and generation settings described below.

## Route differences and original truncation

Source and artifact audit establishes these effective differences:

| Dimension | A | C corrected official replay | Native C diagnostic |
|---|---|---|---|
| Route | Chat completions / server Jinja | Token-ID completions / proxy | Native `/generate` |
| Prompt encoding | Chat messages rendered by server | HF tokenizer, exact token IDs | HF token IDs; verified identical to corrected official C |
| Context cap | No lm-eval token-ID truncation | `max_length=4096`, full shared prompts retained | Full run has same prompt IDs; truncation control keeps last 1023 IDs |
| Generation cap | 1024 | 1024 | 4096 (not the official 1024 cap) |
| Stops | `Question:` | `Question:` + `<eos>` | `Question:` + `<eos>` strings |
| Concurrency | 8 | 16 | Native harness request pattern |
| Scorer | Unchanged strict YAML regex | Same | Same regex applied to native text |

In the original C configuration, `TemplateAPI.max_length=2048` reserves the 1024 generation budget and therefore left-truncates to the final 1023 prompt IDs. **813/840** official shared prompts exceed that limit; 370,471 prompt IDs are dropped in aggregate (median input 1,376; range 962–2,552). The corrected official run removes that known asymmetry for C, but does not remove A/C route, stop, or concurrency differences. The original saved responses lack raw request/response IDs, exact request bodies, and finish metadata, preventing exact reconstruction of the historical requests.

The actual lm-eval model adapter code confirms `local-completions` sends the HF EOS string as an additional stop when the tokenizer is configured; `local-chat-completions` has no EOS string in this run. The saved official samples preserve prompt arguments and generation text but not generated token IDs/count, response `finish_reason`, matched stop, or reasoning field. No unsupported claims about these missing fields are made.

## Native context control and meaning

The aligned native shared-840 C control ran full prompts and the exact last-1023-ID truncation under `/generate`, OFF thinking, greedy decode, stops `Question:` + `<eos>`, and a 4096-token generation budget. It scored **634/840** full-context versus **414/840** truncated; paired full-minus-truncated effect **+26.19 pp**, bootstrap 95% CI **[+22.74,+29.64] pp** (247 full-only correct, 27 truncated-only correct). Actual prompt IDs, generated IDs, token counts, and finish metadata are retained. This is strong evidence that truncation materially harms C under this native condition.

It is not a byte-for-byte reconstruction of the official completions path: native uses `/generate`, and its output budget is 4096 rather than the official 1024. Crucially, native full-context C scores 634, not the official-route C score 609. Therefore the native ablation establishes a context effect but **does not explain the residual full-context official-route A/C difference** or support attributing all historical T021 gap to truncation.

## Classification of the 79 official A/C correctness disagreements

Offline join of the official samples against the native C full-context and truncated controls is reproducible with `runs/classify_t0212_disagreements.py`; the complete per-item output is `/data/sglang-hicache/gemma4-12b/runs/t0212/official-disagreement-classes.json`.

| Official paired outcome | n | Correct strict C response | Wrong extracted C letter | No strict regex match | Native full C target letter | Native truncated C target letter |
|---|---:|---:|---:|---:|---:|---:|
| A-only correct | 48 | 0 | 35 | 13 | 30 | 24 |
| C-only correct | 31 | 31 | 0 | 0 | 15 | 11 |
| Total disagreements | 79 | 31 | 35 | 13 | 45 | 35 |

Among the 48 A-only items, all official C failures are observable output/scoring failures: 35 have a strict-regex-extracted wrong letter and 13 fail the strict regex. This describes how they failed, not why the model generated those outputs. The native full-context output has a target letter for 30/48 of these, while the truncated control does so for 24/48. Conversely, among the 31 official C-only successes, native full C recovers 15 and misses 16; truncated C recovers 11. The per-item outcomes therefore change materially between official and native runs in both directions.

Finish data does not support a simple native budget-exhaustion explanation: among the 79 disagreement items native full C has 78 stop finishes and one length finish; truncated C has 77 stops and two length finishes. Native generation counts and budget are not the official 1024 setting (full-context native uses 4096), so these counts cannot classify historical/official termination. Full per-item records preserve official text/category, and native regex letter, output token count, and finish type for audit.

This classification is descriptive rather than causal. It cannot label each item as “compute”, “EOS”, “stop”, “concurrency”, or “extraction cause”: A/C use different APIs and effective stop lists; official C has 16-way concurrency, and native uses another endpoint/budget. Existing matched protocol phase experiments also show output variability, but their differences are confounded by run sequence/request context and do not isolate a causal concurrency effect. No individual disagreement has a demonstrated implementation defect behind it.

### Controlled EOS-stop list check

To test one observable route difference directly, the exact 79 disagreement prompt-ID arrays were replayed through SGLang's official `/v1/completions` route and the existing lm-eval singleton-batch proxy. Both conditions used the same service, fixed prompt order, 1024-token cap, greedy temperature 0, seed 0, 16 client workers and frozen production FP8/L1 path. The only request-body change was stops `['Question:']` versus `['Question:', '<eos>']`; all request and response text, finish reason and usage are retained in `/data/sglang-hicache/gemma4-12b/runs/t0212/official-stop-list-ab-r2/`.

- `Question:` only: 43/79 target letters; 73 stop and 6 length finishes.
- `Question:` + `<eos>`: 38/79 target letters; 66 stop and 13 length finishes.
- Correctness changed on 33/79; extracted letter or finish category changed on 38/79.
- Both phases completed; wrapper exit 0; service, proxy and lock were cleaned.

This proves the returned completion is highly sensitive to the stop-list condition on this selected disagreement set, but **does not identify EOS-stop as the cause of the official A/C gap**. The two phases were sequential on one running service, and outputs/lengths changed substantially even though the stop string only affects termination; sequence order, cache warmth, batching/numerical trajectory or request seeds cannot be separated by this two-phase run. In particular, adding `<eos>` did not improve aggregate target recovery here. Treat it as a diagnostic sensitivity finding, not a causal estimate or production recommendation. A truly isolated termination effect would require repeated/order-balanced runs and token-level continuation comparison; this stop-list experiment does not satisfy that causal design.

## Compute-defect status and RCA gate

Prior full-vocabulary logits/all-48-layer captures, FP8/BF16 controls, stock-B comparisons, RoPE and layer-scalar/source audits, and aligned native probes are documented in `T0212-PROTOCOL-ALIGNED-NATIVE-V2.md`, `T0212-PROTOCOL-AUDIT.md`, and `PROTOCOL-DIAGNOSIS.md`. They did not isolate a faulty operator. Aligned native OFF targets are 32/32 for both engines at 4096 on the representative 32-case matrix, while token sequences still differ; this is not computational equivalence and does not diagnose the official-route residual.

No reproducible computation anomaly has appeared in the official-vs-native classification. The conditional FP32/source-level investigation remains untriggered; a blind new layer/operator oracle would not identify the confounded transport/trajectory issue. **No production fix was made.** Frozen performance code and historical T021/T021.1 evidence remain unchanged.

## Unified common-chat comparison

- Durable result: `/data/sglang-hicache/gemma4-12b/runs/t0212/unified-official-chat-r1/unified-official-chat-r1-analysis.json`.
- A rows and prompts: `/data/sglang-hicache/gemma4-12b/runs/t0212/unified-official-chat-r1/a-generate/generate.json` and `generate-prompts.jsonl`.
- C rows and prompts (successful arm): `/data/sglang-hicache/gemma4-12b/runs/t0212/unified-official-chat-r1/c-generate-retry2/generate.json` and `generate-prompts.jsonl`; wrapper exit `0`.
- Both arms have 840 unique matched keys and the same fixture digest `b714a24b44d883e94c685f75b6d5cfdf0423a62099f22ae11ba6c596ef77bb00`. Per-item prompt-ID arrays are identical, and server usage prompt counts equal audited counts for all 840 rows in each arm.
- A: 622/840, finish reasons 801 `stop`, 39 `length`; C: 616/840, 797 `stop`, 43 `length`. All length finishes report exactly 1,024 completion tokens.
- The A generation/scoring artifact is complete (840/840) but its first wrapper ended with rc 127 during cleanup after writing the result; the service was subsequently confirmed absent and the GPU idle. A first C attempt was a launch/tokenizer-import failure and produced no generation rows; its partial run directory is preserved. The successful C retry exited 0 and all services/ports/locks were clean afterward. These attempts are not counted as scoring results.
- The 3 pre-existing Gemma4 diagnostic source edits only add environment-gated capture hooks (`SGLANG_T0212_LAYER_DUMP_DIR`, `SGLANG_T0212_LOGITS_DUMP_DIR`) and were excluded from the task commit. They do not alter the frozen `9cc7b886cb` source snapshot. The experiment launch commands do not set those variables; no capture output was produced in these run directories. Historical process environments were not archived, so activation status in every earlier run cannot be proven retroactively from the source diffs alone.

## Acceptance, artifacts, and execution hygiene

| Metric | Result |
|---|---:|
| Official corrected A | 626/840 = 74.52% |
| Official corrected C | 609/840 = 72.50% |
| Paired C−A | −2.024 pp |
| Paired 95% bootstrap CI | [−4.167, 0.000] pp |
| Required margin | lower CI > −2 pp |
| Non-inferiority | **FAIL / not established** |
| McNemar exact two-sided p | 0.0712 (descriptive only) |
| Historical T021 A/C | 610/840 / 393/840 (unchanged) |

Official artifacts:
- A result: `/data/sglang-hicache/gemma4-12b/runs/t0212/protocol-corrected-official-pair-a/lm_eval/gemma4/`; 840 samples.
- C result: `/data/sglang-hicache/gemma4-12b/runs/t0212/protocol-corrected-official-pair-c/lm_eval/gemma4/`; 840 samples; result JSON SHA256 `4f4fce25018d5228b0f191f546a24d9b5eec32ad9319275dbe3704ebb21397e5`.
- Paired analysis: `/data/sglang-hicache/gemma4-12b/runs/t0212/protocol-corrected-official-pair-analysis.json`.
- Native analysis: `/data/sglang-hicache/gemma4-12b/runs/t0212/protocol-aligned-native-v2-shared840-analysis.json` and `/data/sglang-hicache/gemma4-12b/runs/t0212/protocol-aligned-native-v2-shared840-c-truncated-context-analysis.json`.
- Reproducers: `runs/run_t0212_full_context_lmeval_pair.sh`, `runs/analyze_t0212_official_pair.py`, `runs/classify_t0212_disagreements.py`.

The A scoring completed and all 840 rows/results were saved, but its original wrapper exited 2 due to a shell syntax error after scoring. C's initial launch had a readiness-branch syntax error and was retried. The responsible pair wrapper was corrected; `bash -n` passes, analyzer/classifier compile, and the C retry exited 0. Both result sets were validated and joined. Post-run checks recorded no lingering model/evaluation processes or ports, GPU at 1 MiB / 0%, and exclusive lock free. `git diff --check` passes. No workload remains active.

## Risks and closure state

- The corrected official result misses the 2 pp non-inferiority acceptance criterion. Treating p>0.05 or a CI upper endpoint at zero as a pass would be invalid.
- The original historical raw token arrays and finish metadata are unavailable; exact historical terminal behavior is unrecoverable.
- The paired replay is contemporaneous and shared-fixture matched, but A chat vs C completions, EOS stops, and concurrency differ. They are established route differences, not measured causal score contributions.
- Native full-vs-truncated is causal only for that native `/generate` setup; it is not a causal decomposition of the official-route replay.
- Existing T021 benchmark suite results remain as originally reported. The prescribed post-gap-closure acceptance rerun was not triggered because the required MMLU-Pro gate has not passed; do not declare overall T021.2 closure.
- No production compute defect, code repair, or compute RCA has been demonstrated.

**Disposition:** **NO-GO.** The common-chat paired 95% CI lower bound (−2.619 pp) crosses the −2 pp non-inferiority margin, and the corrected official-route replay also fails its corresponding margin. No reproducible compute defect has been demonstrated. Preserve historical scores and frozen compute; do not claim equivalence or run the remaining suite as an acceptance expansion. Any future attempt to change this disposition requires a new authorized, causally justified protocol/compute investigation.

## Commit and worktree

This report and T021.2 task-owned harnesses/control updates are being closed in the current follow-on commit; the separately committed earlier diagnosis remains in history. The three pre-existing modifications to `python/sglang/srt/models/gemma4_{causal,mm,unified}.py` remain excluded. Repository identity and push status are recorded in the closeout.
