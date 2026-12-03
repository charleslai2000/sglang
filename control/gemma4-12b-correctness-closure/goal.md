# T021.2 — Gemma4 12B correctness closure

## Authority and scope

Follow-on to completed T021 and T021.1; neither historical report nor conclusion is modified. Baseline is `39ff7cbd10b18154a0cc098f00ff69f33263867d` (contains T021.1 controls/report) and frozen model/optimized source remains `9cc7b886cb`, tag `gemma4-12b-3090-l1-v1.0`. This is the sole active development line. Performance optimization and three-tier cache work are paused.

The authorized target is the substantive MMLU-Pro strict-score regression between llama.cpp A and optimized SGLang C on the official shared 840 items. Reuse existing A-correct/C-wrong cases and all valid T021.1 evidence. Audit the actual GGUF metadata and deployed generation configuration (BOS/EOS, suppress IDs, stop semantics, repetition penalty, thinking), observe real generation token IDs, and separate sampling/stop/extraction effects from model computation. At the first divergence, force the same complete token history through both engines and compare complete 262,144-element pre-sampling logits, candidate ranks and margins. Where model-computation differences remain material, use llama.cpp's existing `cb_eval` and SGLang's layer-level diagnostics to locate abnormal growth across all 48 layers, then check that layer against an independent FP32 oracle. Prioritize weight mapping/embedding/layer scalars, Full K/V sharing and independent norms, proportional RoPE/rope_freqs, SWA mask/scaling, final norm/head/softcap.

A repair is authorized only for a demonstrated implementation defect. Preserve and restore all frozen compute optimizations; do not emulate llama.cpp low-precision error as the target. Rerun only correctness checks affected by a fix, then rerun the unchanged official paired shared-840 evaluation. If the gap is within the requested 2pp non-inferiority bound, evaluate paired confidence intervals; if uncertain, expand the dataset. Only after the shared MMLU-Pro gap is closed, rerun the remaining T021 benchmarks with unchanged official prompts, scorer and acceptance criteria. Produce one final self-contained report; commit and push all justified code, tests, harness and report.

## Exclusions and constraints

- Do not tune performance, run the tier-cache investigation, reopen T020/T021, or revise their historical findings.
- Do not loosen strict extraction, change prompts/scorer, lower precision, or claim equivalence from top-20/first-token evidence.
- One GPU workload at a time; hold `/tmp/f1-r16b-gpu-exclusive.lock`, with a bounded intent, durable artifacts, exact run identity, and guaranteed process cleanup.
- Use the exact real GGUF at `/data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf` and preserve frozen C optimization switches.

## Completion

A single self-contained report documents: protocol audit; token-aligned first-divergence and complete-logit/rank/margin evidence; all-layer and independent-oracle analysis if needed; any proven fix and affected correctness verification; unchanged paired common-840 result with confidence interval and 2pp bound; then remaining benchmark regressions. Commit/push result and code. A missing proof of a faulty operator is not by itself grounds to close; continue through the ordered causes and full-quality acceptance or record a concrete unavoidable blocker.