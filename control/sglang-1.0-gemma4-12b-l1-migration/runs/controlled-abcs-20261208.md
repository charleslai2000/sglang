# Controlled A/B/C Gemma4 short-request diagnosis (2026-12-08)

## Protocol and fixed input

- Commit intended for test: `20581cb5c865dcfe2afdabf8b1c0be4a84372a78` (runner pushed to `origin/v1.0-3090-gemma4`). The completed A run started on parent `4e9a9ab6dce791cdad4141a109071dab2a5aad01`; source difference is the runner/report only, not production arithmetic.
- GGUF: `/data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf`, SHA256 `93567e57a8fe10b23569b9d9ec38cd005deedf71e29477c421a4b83f418a538b`.
- Fixed token IDs: `[818, 5279, 529, 7001, 563]` (5 IDs), greedily generate 1 token. This is the short prompt that previously produced the looping `01111111` on older frozen-config service. It is not itself the eight-token prompt that spells that string, so the experiment tests same short-input next-token logits rather than claiming a literal replay of the 8-token output.
- Each service is TP1, Triton attention, `.96` memory fraction, Full/SWA target values maintained, graphs disabled (decode + prefill), Radix disabled, max-running-requests=1, same backend/library/model, each run separately holds `/tmp/f1-r16b-gpu-exclusive.lock` and self-reaps. Each request RID is allowlisted for captures.
- All complete next-token logits (262,144 vocabulary) are saved as `.pt` outside Git at `.../tensors/*-next-token-logits.pt`; generated IDs and exact input IDs are also saved. The last saved hidden logits are the model's `next_token_logits` for this request.

## Arms and results

| Arm | GGUF linear path | KV | Result | Evidence |
|---|---|---|---|---|
| A | Native Q4_0 MMVQ/MMQ dispatch | FP8 E5M2 | output `[236770]` | `/data/sglang-hicache/gemma4-12b/runs/controlled-A-20261208T091500Z/` |
| B | opt-in `SGLANG_GGUF_EXACT_LINEAR=1`, CPU GGUF dequant then FP32 GEMM (diagnostic independent linear replacement) | FP8 E5M2 | pending | `/data/sglang-hicache/gemma4-12b/runs/controlled-B-20261208T092000Z/` |
| C | same independent FP32 linear replacement | BF16 | pending | `/data/sglang-hicache/gemma4-12b/runs/controlled-C-20261208T092000Z/` |

Arm A intent says `exact_linear=0`, FP8 E5M2, graphs/radix disabled; its complete RID-matched logits and layer snapshots exist. Model was confirmed to use Q4_0 and exact QKV packed checkpoint shards in the prior matched audit. This records the configured native route, but a per-linear invocation route ledger for this 5-token request is not yet emitted, so exact dispatch by each layer has not yet been independently verified from kernel telemetry. Do not overstate route proof.

## Historical evidence and interpretation limits

- The earlier exact five-ID run at `runs/one-token-20261207T120043Z/` produced `[236770]`, but its logits tensor was overwritten/extracted from service debug records; the snapshot is a separate RID-associated source. This exact token sequence therefore had the same generated ID in that prior run, not `01111111`.
- The prior frozen-config eight-token request `[818,5279,529,7001,563,236771,236770,236770,...]` generated text `01111111`; its evidence is `runs/load-20261206T165037Z/completion.json`. It had no full logits capture and predates this controlled experiment; compare cautiously.
- Historical llama.cpp / old SGLang longer-history logits are not bitwise computational or prompt-equivalent to this short request; use only if the exact request history is established.
- A/B/C interpretation: B recovery vs A would implicate the quantized GGUF matmul path (but also changes accumulation/output rounding); C recovery further vs B would implicate KV dtype/attention numerics (not prove KV alone absent repeated control); all failing would move priority toward loaded weights, norms/scalars, RoPE, residual path, or LM head. Generated-token equality alone is insufficient; compare full logits, top-k/margin and stage captures.

## Current disposition

No production arithmetic has been changed. No arm is accepted as model correctness; graph/replay, production cache-capacity and frozen acceptance remain gated. Finish and inspect B/C artifacts, record dispatch evidence, compare full logits, then determine next smallest same-input check. Preserve all run directories and large tensors outside Git.
