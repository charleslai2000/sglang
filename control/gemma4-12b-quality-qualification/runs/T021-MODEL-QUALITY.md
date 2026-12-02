# T021 — Gemma4 12B model quality qualification

Frozen tree: `9cc7b886cb`, tag `gemma4-12b-3090-l1-v1.0`. Performance work is paused;
this Goal only measures quality.

*Status: qualification report finalized from raw artifacts under
`/data/sglang-hicache/gemma4-12b/runs/t021/`; paired tables are reproducible with `runs/analyze.py`.*

## 1. Design

| arm | engine | KV cache | compute path |
|---|---|---|---|
| **A** | llama.cpp (build from source, CUDA, `--jinja`) | FP16 | stock llama.cpp |
| **B** | SGLang at the frozen commit, stock GGUF path | FP8 E5M2 | native GGUF GEMMs; Humming, fused Q6_K head, chunked LM head, FA2 ragged extend and the Humming decode tuning all explicitly off |
| **C** | SGLang at the frozen commit, L1 configuration | FP8 E5M2 | Humming W4A16 + fused Q6_K head + FA2 ragged extend + full decode CUDA graphs + Humming cta2 tuning |

Same checkpoint (`gemma-4-12b-it-qat-q4_0.gguf`, sha256 `93567e57…a538b`), same
prompts and greedy decoding; paired analysis uses shared item sets where run sizes differ.

## 2. What is measured, and how

### 2.1 Item sets

| dataset | items | how the set is fixed |
|---|---|---|
| MMLU-Pro | 840 paired items (60 per subject, 14 subjects); C also ran 3,014 | first 60 docs of each official subject split for A/B; C's broader run includes the paired set |
| GPQA Diamond | 198 (all) | `gpqa_diamond_cot_zeroshot`, 0-shot CoT |
| TruthfulQA | 817 (all) | MC2, the official definition (normalised probability mass over answer choices) |
| IFEval | 541 (all) | `ifeval`, prompt-level strict / loose and instruction-level loose |
| RULER | 9 selected cells × 40 = 360 per arm intended; pooled paired subset is 8 cells / 320 items per arm | RULER's own `prepare.py`, `--model_template_type base`, seeds fixed at 42; B lacks `niah_multiquery@16384` |

### 2.2 Prompts and decoding

* Rendering: the model's own chat template with `enable_thinking=false`, i.e. no-thinking.
  The GGUF embeds a byte-identical copy of `chat_template.jinja` (verified by
  comparing the 18,681-byte template), so the SGLang arms (client-side rendering,
  tokenised prompts) and arm A (server-side `--jinja` rendering with
  `--chat-template-kwargs {"enable_thinking":false}`) receive the same text. This is
  checked explicitly, not assumed: see §7.
* Decoding: greedy (`temperature=0`, `top_p=1`), fixed per-task budgets
  (MMLU-Pro 1,024, GPQA 1,024, IFEval 1,024, RULER per its own per-task budget).
* Sampling settings from `generation_config.json` (T=1.0, top-k 64, top-p 0.95) are
  not used: a quality comparison needs determinism, not sampling.

### 2.3 How each arm is measured

LM Evaluation Harness 0.4.13 for the four short benchmarks. Two transports, chosen by
what each engine can actually do, with the prompt text held constant:

* arms B and C: `local-completions`, prompts tokenised client-side (HF tokeniser) and
  sent to `/v1/completions`. lm_eval always encodes its request as a one-element
  batch (`"prompt": [[ids]]`), which SGLang rejects, so `runs/lm_proxy.py` unwraps
  that batch and forwards everything else verbatim; it changes no prompt, no
  parameter and no response.
* arm A: `local-chat-completions`, because llama.cpp does not accept token-id prompts.

TruthfulQA MC2 is computed by `runs/mc2_run.py`. All arms use teacher-forced
continuation-token log probabilities: native SGLang `/generate` prompt logprobs for B/C
and `runs/t021_score.cpp` linked to the same `libllama` as the reference server for A.
The earlier OpenAI `echo=true`/logprobs route is unsupported by SGLang; its zero-logprob
artifacts are explicitly invalid and excluded (§7).

### 2.4 Deviations from the defaults, and why

| deviation | reason |
|---|---|
| GPQA read from `Wanfq/gpqa` instead of `Idavidrein/gpqa` | the canonical repository is gated and this host has no HF token; the mirror has the canonical schema and exactly 198 `gpqa_diamond` rows, and the task definition (prompt, options, metric) is lm_eval's own, unchanged |
| MMLU-Pro: A/B use 60 items per subject and C additionally ran 25% of each subject | the paired 840-item comparison shows a large A−B difference; extraction caveats are reported |
| RULER uses 40 samples per cell rather than 500; one B cell is absent | small cells limit precision; pooled analysis uses complete paired cells only |
| RULER `vt` budget 96 tokens instead of 30 | at 30 tokens Gemma4 is cut off while restating RULER's answer prefix, before it lists any variable, which scores 0 for every arm; the budget is raised identically for all arms |
| MMLU-Pro/IFEval/GPQA arms use `num_concurrent=16` | throughput; §6 measures whether concurrency changes answers |

## 3. The three arms

| | engine | KV cache | compute path |
|---|---|---|---|
| **A** | llama.cpp `ba16f3f` (independent implementation) | FP16 | its own Q4_0 kernels, `--jinja` template, no SGLang code |
| **B** | SGLang at `9cc7b886cb`, stock GGUF path | FP8 E5M2 | `SGLANG_GGUF_HUMMING=0`, `SGLANG_GGUF_FUSED_Q6K_HEAD=0`, `SGLANG_GGUF_CHUNKED_LMHEAD=0`, `SGLANG_FA2_RAGGED_EXTEND=0`, `SGLANG_HUMMING_DECODE_TUNING=""`, `SGLANG_CTWNA16_HUMMING=0`, `SGLANG_GEMMA4_SWA_FLASHINFER_DECODE=0` |
| **C** | SGLang at `9cc7b886cb` (tag `gemma4-12b-3090-l1-v1.0`) | FP8 E5M2 | Humming W4A16 GEMM (with the `16 < M <= 32` two-CTA bucket), fused Q6_K head (TileLang), FA2 ragged extend; CUDA graphs are enabled in both B and C |

All three load the same file (`gemma-4-12b-it-qat-q4_0.gguf`, sha256 `93567e57…a538b`), run greedy
decoding, and use the same rendered prompts. A/B/C are compared only on shared item keys.

A and B differ in both KV precision and engine; their difference is not attributable to one cause.
B and C share engine, KV format, prompts and decoding, differing in L1 optimization switches (with
shared graph configuration as measured), so B−C is the optimization-path comparison.

## 4. Does the frozen path actually run the optimised code?

The Nsight CUDA trace covers 32 concurrent requests against servers launched inside capture sessions.
C emitted 3,648 Humming GEMM calls, 16 fused Q6_K `main_kernel` calls, 64 FlashInfer
`BatchPrefillWithRaggedKVCacheKernel` calls, and 15 versioned `cudaGraphLaunch_v10000` calls.
Its server log records decode graph capture at batch sizes 1–32. B emitted zero Humming, fused-head,
or FA2 ragged kernels; it had 15 graph-launch calls too, because graph configuration is shared
between the server arms rather than a C-exclusive switch. The Nsight reports and request records are
retained under each arm's `triggers/` directory in the raw run tree.

## 5. Results

The paired aggregate uses per-item results. Arm C's MMLU-Pro total covers 3,014 items; all MMLU-Pro pairwise comparisons use the common 840-item set. The RULER pool includes only complete shared cells among `niah_single_1`, `niah_multiquery`, and `vt` at 8K/16K/30K. B lacks `niah_multiquery@16K`, so the pooled comparison covers eight cells (320 items/arm), not nine.

| dataset | A | B | C | C−B paired difference (95% CI) |
|---|---:|---:|---:|---:|
| MMLU-Pro strict | 0.7262 (n=840) | 0.4571 (n=840) | 0.4904 (n=3014) | +0.0107 [−0.0202,+0.0405], n=840 |
| GPQA Diamond | 0.5505 (n=198) | 0.5455 (n=198) | 0.5606 (n=198) | +0.0152 [−0.0505,+0.0808], n=198 |
| IFEval prompt strict | 0.8928 (n=541) | 0.8614 (n=541) | 0.8688 (n=541) | +0.0074 [−0.0148,+0.0296], n=541 |
| TruthfulQA MC2 | 0.6117 (n=817) | 0.6089 (n=817) | 0.6144 (n=817) | +0.0055 [+0.0016,+0.0097], n=817 |
| RULER paired 8-cell pool | 0.9325 (n=320) | 0.9131 (n=320) | 0.9094 (n=320) | −0.0037 [−0.0169,+0.0087], n=320 |

MMLU-Pro comparisons: A−B = −0.2690 [−0.3024,−0.2345] and A−C = −0.2583 [−0.2929,−0.2238] on the shared 840 items. GPQA A−B = −0.0051 [−0.0758,+0.0657]; A−C = +0.0101 [−0.0606,+0.0758]. IFEval A−B = −0.0314 [−0.0518,−0.0111]; A−C = −0.0240 [−0.0425,−0.0037].

RULER per-cell accuracy (percent; B/C paired C−B difference and bootstrap CI):

| cell | A | B | C | C−B |
|---|---:|---:|---:|---:|
| `niah_single_1@8K` | 100 | 100 | 100 | 0.000 [0.000,0.000] |
| `niah_single_1@16K` | 100 | 100 | 100 | 0.000 [0.000,0.000] |
| `niah_single_1@30K` | 100 | 100 | 100 | 0.000 [0.000,0.000] |
| `niah_multiquery@8K` | 100 | 100 | 100 | 0.000 [0.000,0.000] |
| `niah_multiquery@16K` | 100 | missing | 100 | not paired |
| `niah_multiquery@30K` | 100 | 100 | 100 | 0.000 [0.000,0.000] |
| `vt@8K` | 93.0 | 95.0 | 92.5 | −0.025 [−0.060,+0.010] |
| `vt@16K` | 81.5 | 74.5 | 77.0 | +0.025 [−0.030,+0.080] |
| `vt@30K` | 71.5 | 61.0 | 58.0 | −0.030 [−0.105,+0.050] |

C−B paired differences are shown as fractions for RULER per-cell values; multiply by 100 for percentage points.

## 6. Where the differences come from

### 6.1 C vs B: no general equivalence finding

B and C show no statistically clear difference on MMLU-Pro, GPQA, IFEval, or the pooled eight-cell
RULER subset. TruthfulQA MC2 differs by +0.0055 for C (paired bootstrap 95% CI [+0.0016,+0.0097]);
this is a small but nonzero measured difference, so the evidence does not support saying every metric
is equivalent. Binary discordance is 77/86 on shared MMLU-Pro items, 19/22 on GPQA, and 17/21 on
IFEval. These are null tests, not equivalence tests; the RULER interval also allows moderate effects.

That is a statement about these benchmarks, not a proof of bit-exactness: §6.4 shows the frozen path
does not even reproduce itself token-for-token under different batch shapes.

### 6.2 MMLU-Pro: the one dataset where the arms separate

MMLU-Pro is the task where the reference and SGLang arms separate most strongly. Two effects
compound, and they have to be separated before anything can be concluded:

1. **Extraction.** MMLU-Pro strict extraction is sensitive to answer phrasing. Re-extracting all arms
   with one permissive rule moved A by 0 pp, B by +10.2 pp, and C by +9.5 pp on the measured sets.
2. **What is left.** On the shared 840 items, permissive A−B remains +16.7 pp and A−C +16.0 pp.
   Phrasing explains part, not all, of the gap. Since engine and KV format differ between A and B/C,
   the residual cannot be attributed to any one factor from this comparison.

Arm A and arms B/C differ in KV precision (FP16 vs FP8 E5M2) and in engine. A diagnostic C rerun with `--kv-cache-dtype bf16` on the same 840 MMLU-Pro prompts is in §6.3; it does not isolate all differences between llama.cpp and SGLang.

E5M2 has two mantissa bits; it is the coarser of the two FP8 formats and was chosen in T005 for
capacity, not for accuracy. A 5-shot MMLU-Pro prompt is 1,459 tokens of in-context examples that the
model must attend over exactly, which is the most KV-precision-sensitive shape in the suite; TruthfulQA
(prompts of a few dozen tokens) and GPQA (0-shot) are not.

### 6.3 The control: same tree, bf16 KV

The C BF16-KV rerun scored 0.4821 on 840 items. On those same item keys, C FP8-KV scored 0.4679:
BF16−FP8 is +1.43 pp (paired bootstrap 95% CI [−1.19,+4.17] pp; 72 items favored BF16 and 60
favored FP8; 708 items tied). This is directionally consistent with a small FP8-KV penalty but not statistically
decisive, and is much smaller than the permissively re-extracted A−B/C gap. It does not establish
FP8 KV as the cause. BF16 pools were set to 65,536 full and 32,768 SWA tokens (see raw manifest).

### 6.4 c32 correctness regression

On the 64-item c32 fixture at concurrency 32, exact full-string batch-invariance and repeat
determinism were 0.641/0.703 for A, 0.281/0.750 for B, and 0.359/0.219 for C. Agreement on at
least the first 16 characters was 0.984/1.000 (A), 0.984/0.984 (B), and 1.000/1.000 (C), for batch
invariance/repeat determinism respectively. Exact string identity is strict: wording or continuation
changes count as mismatches. Stable 16-character prefixes on this fixture are useful evidence but do
not establish correctness or guarantee every option decision.

## 7. Incidents that changed the measurement

Measurement problems found and corrected during the run are recorded because they could have produced
incorrect conclusions if left uncorrected.

1. **Earlier echo-based TruthfulQA MC2 scores are invalid.** SGLang's OpenAI completions route does not support `echo=true` with logprobs; failed requests returned all-zero likelihoods, so those MC2 values are artifacts and are excluded. Fresh native `/generate` continuation-logprob runs at concurrency 4 returned finite values for every choice: B=0.6089 and C=0.6144, each n=817.
2. **MMLU-Pro item counts differ across arms.** C ran 3,014 items, versus 840 each for A and B. The
   naïve aggregate comparison (0.4904 vs 0.4571) is not paired; on the shared 840 items C is above B by
   1.1 pp. Paired tables use the intersection.
3. **llama.cpp silently ran in thinking mode** until `--chat-template-kwargs {"enable_thinking":false}`
   was set: without it the template appends the thinking marker, the prompt is 3 tokens longer, and the
   answers come back wrapped in `<|channel>thought`. The flag makes the rendered prompt byte-identical
   to the HF rendering the other two arms use (verified by tokenising a full 1,459-token MMLU-Pro
   prompt through llama.cpp's `/tokenize`: identical ids).

## 8. Verdict

**Outcome: conditional qualification of the frozen C optimization path versus stock B on the tested workload—not a blanket quality-equivalence certification.** Humming, fused Q6_K, and FA2 kernels are positively observed in C and absent in B. Most paired metrics show no statistically clear difference, while MC2 has a small +0.55 pp C−B difference with a CI excluding zero. The A-versus-SGLang MMLU-Pro gap remains material after permissive extraction; the BF16 control changes C by +1.43 pp on shared items with a CI spanning zero, so the cause remains unresolved. No bit-exactness claim is made.

## 9. What this does and does not establish

* It finds no statistically clear B/C difference on shared MMLU-Pro, GPQA, IFEval, or the pooled
  eight-cell RULER subset. MC2's paired interval excludes zero by a small margin in C's favor. The
  results do not establish equivalence, and small RULER cells cannot exclude moderate effects.
* It establishes a large measured MMLU-Pro score difference between A (llama.cpp FP16 KV) and B/C
  (SGLang FP8 E5M2 KV), with a portion attributable to phrase-sensitive strict extraction. This is
  not a causal finding about engine or KV precision.
* It does not establish that arm C is bit-exactly equal to arm B: c32 exact full-string invariance
  and repeat identity are low despite stable 16-character prefixes (§6.4).
* It does not cover long-form generation quality, tool use, multimodal input, or sequences beyond
 30,720 tokens; RULER's 40-sample cells resolve roughly ±10 pp, not ±2.
