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
- Correction after broader source search: v1.0.0 **does contain** `gemma4_causal.py`, `gemma4_mm.py`, `gemma4_unified.py`, Gemma4 attention/config overrides and model-config handling for `Gemma4ForCausalLM`; the initial negative search was incomplete. Compare the exact target's model source and architecture support file-by-file against `3090-24g-hicache` before defining the port. Confirmed loader gap requiring investigation: v1.0's `GGUF_HF_NAME_MAP_BUILDERS` has only Muse Glimmer and no Gemma4 map; its generic path falls back to `gguf-py` architecture names and `AutoModelForCausalLM.from_config`. Target `model_type=gemma4_text`; establish pinned `gguf` support and whether HF config/model mapping handles this target.
- Initial shallow clone could not be pushed (missing parent objects); unshallow fetch completed, preserving release history, and clean baseline push succeeded.
- Workstation: RTX 3090 SM86, driver 580.178.04, CUDA toolkit 12.9 (`nvcc` under `/usr/local/cuda-12.9/bin`), disk free 36 GiB. Existing `/home/ubuntu/venvs/sglang-3090` and old repository are untouched. New venv `/home/ubuntu/venvs/sglang-v1.0-m02`; official editable dependency install completed successfully in task `bg_f75c61ec85a23a5e`: editable `sglang==1.0.0`, PyTorch `2.14.1+cu130`, CUDA toolkit Python packages 13.0, FlashInfer 0.7.4, Humming 0.1.18, TileLang 0.1.12 and sglang-kernel 0.4.11. Rust `sglang-server` full LTO build completed. Smoke imports pass; CUDA available on RTX 3090 SM86; no model/GPU workload started.
- No GPU model workload or service started. Finish comparing upstream Gemma4 loader, quantization and graph integrations against the frozen L1 profile to define only the missing port before bounded smoke tests.

## Remaining
Bootstrap the official release environment; perform minimal build/kernel/service checks; inspect/retain upstream implementations; port only missing L1 functionality in dependency order; validate and benchmark; keep this task/report current and push small commits. Project-exclusive GPU lock required for all GPU workload wrappers. Do not stage any old-repo file into this new repository.
