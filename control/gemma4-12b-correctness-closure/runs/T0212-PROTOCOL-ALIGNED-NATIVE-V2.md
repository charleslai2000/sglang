# T021.2 aligned native A/C replay v2

## Scope and conditions

This is a diagnostic replay, not a replacement for T021's official common-840 score. It ran the frozen 32-case stratified fixture from `/data/sglang-hicache/gemma4-12b/runs/t0212/protocol-cases.json` against the exact GGUF (SHA256 `93567e57a8fe10b23569b9d9ec38cd005deedf71e29477c421a4b83f418a538b`) through each engine's native generation API. Both arms received the identical per-condition prompt token IDs, greedy sampling, OFF and ON template variants, 1,024 and 4,096 output-token limits, and literal `Question:` / `<eos>` stop strings. The original case-sensitive MMLU-Pro regex `answer is \(?([ABCDEFGHIJ])\)?` was applied unchanged to returned text. Raw responses, actual output token IDs/counts, request bodies, and finish metadata are preserved for every row (128 rows per arm).

C used the production-default FP8 E5M2 KV cache and frozen L1 performance configuration. A used llama.cpp `llama-server` with F16 K/V cache, seed 0, and the deployed `--chat-template-kwargs '{"enable_thinking":false}'`; ON was controlled by the exact ON token-ID prompt, not the server template flag. No prompt, scorer, or historical official sample was changed.

Durable artifacts:
- C: `/data/sglang-hicache/gemma4-12b/runs/t0212/protocol-aligned-native-v2-c/{intent.txt,results.json,client.log,exit.txt}`
- A: `/data/sglang-hicache/gemma4-12b/runs/t0212/protocol-aligned-native-v2-a/{intent.txt,results.json,client.log,exit.txt}`
- Pair analysis: `/data/sglang-hicache/gemma4-12b/runs/t0212/protocol-aligned-native-v2-analysis.json`
- Reproducer: `runs/run_protocol_aligned_native_v2.py` and `runs/run_protocol_aligned_native_v2.sh`

Both wrappers exited 0 after recording 128/128 rows and cleaning up services. The designated GPU lock was released; GPU returned to 1 MiB / 0% utilization. Python compilation, LSP diagnostics, and `git diff --check` passed.

## Results

The tokenizer control is verified from the actual request arrays: OFF prompts end in the thought-channel prefix token sequence (ending IDs `100,45518,107,101`) and do not contain `<|think|>` ID 98; ON prompts contain ID 98 in the system prefix and differ from OFF. Each A/C pair had byte-for-byte identical prompt ID arrays at the same thinking setting. This establishes the sent condition rather than trusting the intended launch flags.

Official-regex target matches by condition:

| Thinking | max tokens | A | C | paired extracted letters equal | identical generated-ID sequences |
|---|---:|---:|---:|---:|---:|
| OFF | 1,024 | 32/32 | 31/32 | 31/32 | 3/32 |
| OFF | 4,096 | 32/32 | 32/32 | 32/32 | 1/32 |
| ON | 1,024 | 7/32 | 8/32 | 29/32 | 1/32 |
| ON | 4,096 | 20/32 | 20/32 | 25/32 | 0/32 |

For OFF, A ended with actual token 106 in all 64 runs. C ended with token 106 in 31/32 at 1,024 and all 32 at 4,096; the exception (`business:51`, 1,024) hit the 1,024 cap without the terminal answer. All OFF/4,096 targets match, despite only one identical complete token sequence. At OFF/1,024 the single strict target miss is C's cap-limited `business:51`; the other 31 target letters match. This small stratified probe therefore does not show a material residual OFF answer-extraction gap after aligning tokenized prompts, greedy generation, stops, and scoring.

Thinking ON is highly length/trajectory sensitive in both engines, not a clean compute-parity control: at 1,024 tokens A had 22 budget finishes and C 21; at 4,096 A had 10 and C 11. There are also literal `Question:` stops in both arms (A 3 per budget; C 4 at 1,024 and 3 at 4,096). Correct target extraction is 7 vs 8 at 1,024 and 20 vs 20 at 4,096. The exact ON prompt IDs were paired, but this condition deliberately changes the prompt relative to OFF and frequently runs out of budget; it cannot be used to infer a production-compute defect.

Finish metadata differs by engine: llama.cpp reports `eos`, `word`, or `limit`, while SGLang reports structured `stop`/`length` and may identify matched token 106 or text `Question:`. The returned actual IDs show the common OFF terminal token is 106 even though those labels differ. Neither native endpoint supplied a `reasoning_content` field; both raw responses and output token IDs are kept, so no `reasoning_content` inference is made. This confirms the original missing-metadata audit's limitation: the 136 official C no-terminal records still cannot be retrospectively classified by true generated count, finish cause, EOS, or reasoning field.

## Interpretation and next action

The aligned OFF probe supplies no evidence of a significant surviving 32-case strict-answer gap: at the official 1,024 cap the only C miss is an observed genuine cap hit, and at 4,096 all targets match. Generated sequences still diverge substantially, so matching extracted answers is not proof of computational equivalence. The ON condition also shows expected protocol/length sensitivity. These findings do not identify the cause of the original shared-840 difference (official A=610/840, C=393/840), nor do they show that the original `/v1/completions` transport is fully reproduced by the two native APIs.

Consequently, the conditional layer-11/13 identical-operator-input FP32 oracle is not triggered: no material residual gap under the aligned OFF answer protocol, and no causal operator hypothesis has been isolated. Do not perform a blind layer oracle or change production code. Preserve the original T021 result/scorer. The unchanged shared-840 acceptance rerun remains unjustified because this probe demonstrates no production/evaluation correction to apply; official result and T021.2 closure stay open pending evidence that connects the observed native behavior to the original official run or isolates a concrete compute defect.
