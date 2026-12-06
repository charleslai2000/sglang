# M02 — Gemma4 12B L1 migration

Status: ACTIVE

## Work area
New independent repository: `/home/ubuntu/workspaces/3rdparty/sglang-1.0`, branch `m02/gemma4-12b-l1`.

## Objective
Restore the explicitly listed, previously accepted Gemma4 12B L1 production capabilities on the exact SGLang v1.0.0 source baseline; validate numerical, cache/graph, targeted T021.2 and matched frozen T020 metrics; deliver one consolidated report. Do not migrate L2/L3 or other models/hardware, rerun the 4200-item test, or add optimizations.

## Inputs and frozen acceptance references
- Official tag `v1.0.0`, peeled commit `168f85b3a1d85935da845cef2dd7fdd777329db1`.
- GGUF `/data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf`, SHA256 `93567e57a8fe10b23569b9d9ec38cd005deedf71e29477c421a4b83f418a538b`.
- T020 frozen report `control/gemma4-12b-l1-performance/runs/T020-L1-PERFORMANCE.md`; T020.2 and T020.3 reports under same `runs/` directory.
- T021.2 prior frozen fixtures/scorers and artifact definitions under `/data/sglang-hicache/gemma4-12b/runs/t0212/` and `control/gemma4-12b-correctness-closure/`.
- Preserve old repo `/home/ubuntu/workspaces/3rdparty/sglang-hicache` and three existing diagnostic modifications unchanged.

## Completion
All user-specified L1 features either verified already in v1.0.0 or narrowly restored; exact weight representation/oracle and owner/capacity/lifecycle checks pass; graph capture/replay and fallbacks pass; targeted frozen quality fixtures pass without rerunning the 4200 expansion; T020-compatible resource/configuration and matched TPS/TTFT/TPOT data are measured with no hidden capacity or feature reduction; one report includes actual code delta, evidence, risks, unresolved blockers and final pushed SHA/remote/worktree status.

## Progress
- Created `/home/ubuntu/workspaces/3rdparty/sglang-1.0` as a separate official clone. `upstream=https://github.com/sgl-project/sglang.git`; `origin=https://github.com/charleslai2000/sglang-1.0.git`.
- Pushed clean, full-history official release commit to `origin/main`; confirmed remote `HEAD` and `main` equal `168f85b3a1d85935da845cef2dd7fdd777329db1`. New branch `m02/gemma4-12b-l1` tracks origin and is pushed.
- v1.0 source check: confirms built-in `fp8_e5m2` and the platform-registered KV dtype mechanism are present; the prior M01 claim that no KV dtype registration exists was wrong. Extent does not appear among release `StorageBackendFactory` registrations; only several other built-in backends appear. Correct the assessment in the final M02 report based on exact source evidence.
- Correction after broader source search: v1.0.0 contains `gemma4_causal.py`, `gemma4_mm.py`, `gemma4_unified.py`, Gemma4 config overrides and `Gemma4ForCausalLM` registry support; the initial negative search was incomplete. Exact target config resolves to `Gemma4TextConfig`/`gemma4_text`, and `ModelRegistry` supports `Gemma4ForCausalLM`.
- Confirmed loader gap: pinned `gguf==0.19.0` knows architecture `gemma4` (enum 51), but generic GGUF loader matches config `model_type` to `MODEL_ARCH_NAMES`; target `gemma4_text` does not match `gemma4`. Since v1.0 `GGUF_HF_NAME_MAP_BUILDERS` has no `gemma4_text` entry, its loader raises `RuntimeError: Unknown gguf model_type: gemma4_text` before model construction. Old HiCache contains a target-specific 48-layer map and strict coverage validator: 667 tensors, skip only `rope_freqs.weight`, tied output legitimately omitted.
- Performance audit: v1.0 GGUF Q4_0/Q6_K uses generic `ggml_mul_mat*`/dequantization; no GGUF Humming conversion, CTA2 tuning hook, chunked LM-head dispatch, fused Q6_K head or FA2 ragged extend/prefix-budget path was found. These are missing accepted L1 capabilities. T020.2 measured fused-head b32 decode +16.1% and head latency 6.15→2.11 ms, with numerical-oracle and graph-replay checks; T020 records Humming, FA2 ragged prefill and production capacities.
- Bootstrap completed: isolated venv `/home/ubuntu/venvs/sglang-v1.0-m02` installed official editable SGLang 1.0.0 and all dependencies, including Rust `sglang-server` LTO build. Python 3.12.3, PyTorch 2.14.1+cu130, FlashInfer 0.7.4, Humming 0.1.18, TileLang 0.1.12, sglang-kernel 0.4.11; CUDA available on RTX 3090 SM86. CPU smoke imports pass; no model/GPU workload has run. GPU idle; disk free 36 GiB.
- Old Gemma4 source diff versus v1 is substantial (causal 334 insertions/189 deletions, multimodal 109/71, unified 7/27). Retain upstream versions; port only required functionality through v1 APIs.
- Initial shallow clone could not be pushed (missing parent objects); unshallow fetch completed, preserving release history, and clean baseline push succeeded.
- Workstation: RTX 3090 SM86, driver 580.178.04, CUDA toolkit 12.9 (`nvcc` under `/usr/local/cuda-12.9/bin`), disk free 36 GiB. Existing `/home/ubuntu/venvs/sglang-3090` and old repository are untouched. New venv `/home/ubuntu/venvs/sglang-v1.0-m02`; official editable dependency install completed successfully in task `bg_f75c61ec85a23a5e`: editable `sglang==1.0.0`, PyTorch `2.14.1+cu130`, CUDA toolkit Python packages 13.0, FlashInfer 0.7.4, Humming 0.1.18, TileLang 0.1.12 and sglang-kernel 0.4.11. Rust `sglang-server` full LTO build completed. Smoke imports pass; CUDA available on RTX 3090 SM86; no model/GPU workload started.
- Target Gemma4 GGUF name-map and loader registration implemented in the independent repo (currently uncommitted WIP): maps full/SWA tensor names according to `attention_k_eq_v` and per-layer types; validates no unmapped source tensors, missing required tensors, and explicitly permits only `rope_freqs.weight` metadata and tied-head omission. Frozen GGUF verifies 667 source tensors, all mapped/accepted; output.weight absent; types F32=338, Q4_0=328, Q6_K=1. Loader map/coverage dispatch is exercised.
- Four isolated-environment CPU unit tests pass: full-vs-SWA K/V mapping, malformed layer_types rejection, frozen real-GGUF 667-tensor coverage plus actual loader dispatch, and rejection of a synthetic unknown-tensor GGUF. No model weights loaded, GPU work/service not started. `git diff --check` passes. Next run model-config and pool-derivation checks, then stage this tested functional slice before implementing the accepted L1 kernel/cache integrations.

## Remaining
Implement and verify the Gemma4 GGUF 667-tensor map/coverage; port only necessary model differences while retaining official v1 code; restore frozen Q6_K fused head, Q4_0 Humming W4A16/CTA2 and FA2 ragged extend/prefix budget; validate numerical behavior, KV ownership/capacity/lifecycle, CUDA Graph, targeted T021.2 fixture and matched T020 performance; keep this task/report current and push small commits. Project-exclusive GPU lock required for all GPU workload wrappers. Do not stage any old-repo file into this new repository.
