# T021.2 aligned logits capture status

Interim diagnostic record; not a replacement for the final report.

## llama.cpp A capture

Artifacts: `/data/sglang-hicache/gemma4-12b/runs/t0212/llama-aligned-r2/`.

The temporary executable parses fixture decimal IDs directly into `llama_token` (no retokenization), runs `cb_eval`, and writes all layer records plus the final 262,144 logits. Histories: biology index 0 (1,476 tokens; shared generation prefix 17), chemistry index 2 (1,715; prefix 30), law index 14 (1,481; prefix 5). Callback records repeat complete 48-layer passes for prompt batches; parser verifies `l_out-0..47` and extracts the final batch's last-token hidden vector.

All three A captures parse: 48 layers and 262,144 finite logits. Argmax/margin: biology 202022/0.0722141; chemistry 107/0.4286404; law 14421/0.2979717.

## C full-logit comparison

Run `c-aligned-r5` captured the same exact prompt-plus-A-prefix token IDs via `/generate input_ids`, using the frozen C service path (FP8 E5M2 KV, Humming/CTA2, fused Q6K head, chunked LM head, FA2 ragged extend, full decode graphs). Exact C vectors and per-request metadata are under `/data/sglang-hicache/gemma4-12b/runs/t0212/c-aligned-r5/`. Corrected run `c-aligned-r7` repeats the same three requests and saves each request's 48 layer vectors individually alongside the logits, in `/data/sglang-hicache/gemma4-12b/runs/t0212/c-aligned-r7/`; A/C logits remain aligned (argmax, top-10 set, full vector statistics are in `layer-logit-analysis-r7.log`).

A and C argmax IDs match for all three: biology 202022, chemistry 107, law 14421. C one-token responses equal their raw-logit argmax. The actual divergent A/C continuation tokens were biology 104914/202022, chemistry 107/609, law 14421/12882. Full-vocabulary cosine: 0.999527, 0.999429, 0.999598; max absolute logit delta: 1.220, 1.076, 1.001; RMSE: 0.18897, 0.15299, 0.18529. Top-10 sets match in all cases (near-tie order differs). A/C margins: 0.0722/0.3640, 0.4286/0.3540, 0.2980/0.3640. Thus immediate selected-token disagreement on these forced histories is not present; model vectors are close but not bit-identical.

## C layer output probe

Layer capture was added inside `Gemma4TextModel.forward`; it records only final prefill-token outputs for all 48 layers, each width 3840. The corrected `c-aligned-r7` client snapshots files per request and saved all three aligned histories' C layer vectors; `c-aligned-r6` remains as an earlier failed-association diagnostic.

Reanalysis of the now-associated vectors against A's final-token `l_out-0..47` shows the previous r6 mapping was wrong and its very large layer-10 apparent spike must be discarded. R7 relative L2 across all 48 layers has common shape: layers 0-1 ~0.78-1.09, layer 2 ~0.38-0.58, layer 3-10 generally ~0.55-1.25; layer 11 is 1.23 (biology), 2.02 (chemistry), 1.58 (law), layer 12 is 1.07-1.42, then layer 13 drops to ~0.09-0.12; layers 13-45 are roughly 0.1-0.75, final layer 47 ~0.02-0.03. The norm/scale clue changes the interpretation: GGUF layer output scalars are layer 10 `0.13671875`, layer 11 `0.0037384`, layer 12 `0.6953125`, layer 13 `0.65625`. Layer 11 is a full-attention layer. Thus its unusually small scalar is checkpoint data, mapped as `layer_output_scale.weight -> layer_scalar`, and the sharp boundary behavior is plausible from the architecture plus RMSNorm; it is not evidence that SGLang omitted/changed this scalar.

## Offline RoPE audit

The deployed text config has Full `head_dim=512`, `partial_rotary_factor=0.25`, `rope_theta=1e6`, `rope_type=proportional`; SWA has head dim 256, default RoPE, theta `1e4`. SGLang's attention constructor passes full head dim to `get_rope`, which scales rotary_dim to 128; `Gemma4RotaryEmbedding` uses 64 active angles with exponents `2*i/512`, followed by 192 identity angles. This matches the Hugging Face proportional-RoPE implementation, which sets 64 active angles for global head dim 512 and pads the remaining 192 inverse frequencies with zero.

The llama.cpp GGUF has `rope.dimension_count=512`, `_swa=256`, bases 1e6/1e4. Its Full `rope_freqs.weight` vector has 256 entries: 64 factors equal to 1.0, followed by 192 equal to 1e30; this represents the active 128 rotary dimensions followed by effectively disabled dimensions. Comparing the equivalent inverse-frequency vectors at positions through 262143 gives maximum cos/sin difference below 8.3e-27 in float64 arithmetic. The observed 512-dimension Full RoPE metadata therefore does not identify a partial-RoPE parameter mismatch; the unusual GGUF `1e30` values are the disabled frequencies, not a scale defect.

Both SGLang and llama.cpp use NeoX-style pairing for this model. SGLang's `Gemma4RotaryEmbedding` applies the first 64 angles across the two halves of a 512 head and leaves the remaining dimensions unchanged. llama.cpp uses its ordinary NeoX RoPE kernel with 128 active dimensions and `rope_freqs` factors. The HF config and GGUF-derived implementation agree on active-angle count, exponent denominator, and position scaling. This is an offline source/configuration equivalence check; it does not replace an empirical Q/K RoPE tensor comparison or explain the broad score gap. The T016 report records all 666 mapped tensors covered and the 48-layer scalar mapping; its served-weight audit and Q/K/V/O, MLP and tied-head FP32 dequantization oracle passed at max relative error 2.6e-3–2.0e-2, with first-token CPU forward parity. This inherited result weakens a generic loader/dequantization defect hypothesis.

Remaining limitations: the earlier layerwise observations are cross-engine activations from different compute graphs/activation precision, not a standalone assertion of equality. The R7 raw vectors are associated correctly; dimensions and indexing are validated. Full logits remain close and all three forced-history argmax/top-10 sets match. No specific erroneous operator has been demonstrated. The next justified question is whether layer-11 full-attention's distinct K/V/RoPE/mask path or precision is responsible on the long histories; if pursued, inspect the existing T021.1 oracle/matrix and acquire a tightly controlled stock-vs-frozen C layer-boundary comparison before changing production.

### FP8 vs BF16 KV isolation

`c-aligned-bf16-r1` repeated the exact three prompt+common-prefix histories on the same frozen C compute path and changed only KV dtype to BF16 (small diagnostic cache reservations; not a capacity/performance result). It completed and saved full logits and every layer vector. Against llama.cpp A, BF16-C cosine/RMSE are biology 0.999530/0.1901, chemistry 0.999686/0.1129, law 0.999756/0.1528; argmaxes remain 202022/107/14421. Relative L2 at layers 10/11/12/13/47 is nearly unchanged from FP8-C: biology 1.161/1.234/1.069/0.119/0.030; chemistry 1.056/2.019/1.414/0.107/0.017; law 1.108/1.582/1.134/0.092/0.020. Hence the distinctive layer-11/13 profile is not caused by E5M2 KV cache quantization.

Direct BF16-C vs FP8-C full-logit cosine/RMSE: biology 0.999783/0.1364, chemistry 0.999560/0.1367, law 0.999744/0.1505; all three argmaxes match. This quantifies modest KV-dtype effects, not score-level causality. At law history the BF16 margin to runner-up is only 0.0527 versus 0.2617 for FP8, despite the same argmax; this is a useful sensitivity detail but does not establish either as more accurate without an oracle/paired outcome.

The C capture wrappers completed with exit 0 and cleaned up their services; GPU returned to 1 MiB used and the lock is free. Python compilation and `git diff --check` pass.

## Attention to residual/scalar ordering

The source-level layer 11 paths use the same ordering: RMSNorm on attention output, add attention residual, RMSNorm on FFN input, GELU MLP, post-FFN RMSNorm, add residual, multiply by the layer scalar. llama.cpp labels this scalar application immediately before `l_out`; SGLang's fused `gemma_rmsnorm_residual_scalar` encodes `(post_ff_norm(h) + residual) * layer_scalar`. Since this model is dense (not MoE) and has no PLE (`hidden_size_per_layer_input=0`), the corresponding conditional fused path is active. Source inspection alone does not prove bitwise equality.

## Stock-B versus frozen-C BF16-KV comparison

A bounded stock-B service capture was run with BF16 KV on the same three exact histories, same 48-layer dump hook and full-logit capture. Intent and output are under `/data/sglang-hicache/gemma4-12b/runs/t0212/b-stock-aligned-bf16-r1/`; wrapper exit 0, model service cleaned up, GPU and lock free. Full logits and all per-layer vectors are present. Against llama.cpp A, stock B has the same argmax for biology and chemistry, but chooses token 12882 rather than A's 14421 for law; full-vector cosine/RMSE/max absolute delta are respectively 0.99846/0.3464/1.702, 0.99682/0.3837/3.669, and 0.99850/0.3814/2.818. B/C-by-A all retain the common layer 11 peak and layer 13 drop, so that signature is not specific to frozen-C optimizations.

Direct stock-B vs frozen-C BF16 logits: cosine/RMSE/max delta are biology 0.99861/0.3279/1.488, chemistry 0.99683/0.3845/3.932, law 0.99857/0.3559/2.355; the first two argmaxes agree, while law B picks 12882 and C picks 14421. Top-10 overlap is 10/10, 10/10, and 9/10. Layer-relative L2 of stock B vs frozen C around the focal layers 10/11/12/13 is small (biology .0524/.0099/.0066/.0068; chemistry .0486/.0106/.0069/.0060; law .0662/.0134/.0095/.0108); early layers and final output differ more (layer 0 .029-.037, layer 45 .040-.063, layer 47 .040-.053). Thus the frozen optimizations do not generate the characteristic A-vs-SGLang 11/13 pattern. The modest stock/frozen logits differences can reorder near ties (law), but no one optimization or defect is isolated. This result weakens the theory that frozen C causes the A/C MMLU-Pro gap; it does not establish engine equivalence or score-level causality.

## Selected-16 official sample cross-tab

All 16 token-ID API captures are paired to their official T021 sample outputs (including `computer_science`, whose filename label differs from the probe's `computer` subject label). Every A output scores strictly correct; all paired C outputs score strict wrong. Of the 16 C outputs, five end in the target letter under a simple diagnostic parser but miss strict phrase extraction, eight have no usable terminal letter (several are cut off by the 1,024-token budget), and three end in a wrong letter. The token traces show each arm later emits EOS 106, but lm-eval completion text may be capped or truncated by max tokens. This sample demonstrates both answer-format/length effects and actual content disagreements; it does not estimate their proportions across the entire 840.

For the full shared set, a separate read-only cross-tab of the original T021 A/C sample files (`/data/sglang-hicache/gemma4-12b/runs/t0212/shared840-extraction-cross-tab.json`; generator `runs/analyze_shared_extraction.py`) finds 247 A-strict-correct/C-strict-wrong items: 77 C responses contain the target letter under its diagnostic parser, 136 have no terminal letter, and 34 end in a wrong letter. This diagnostic parser differs from the official permissive re-extraction rule and is not a replacement scorer; the official paired extraction/scoring remains unchanged.
