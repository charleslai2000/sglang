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
- Important new gap: exact official v1.0.0 tree has no `Gemma4ForCausalLM`/`gemma4_text` references in its Python source, although the exact 12B config declares `Gemma4ForCausalLM` and `model_type=gemma4_text`. Thus this is not just an L1-performance port: causal model/config/dispatch restoration is prerequisite. Existing upstream Gemma4 code supports other architectures, and must not be assumed to cover this text-only model. Audit required v1.0 APIs before any narrow backport.
- Initial shallow clone could not be pushed (missing parent objects); unshallow fetch completed, preserving release history, and clean baseline push succeeded.
- Workstation: RTX 3090 SM86, driver 580.178.04, CUDA toolkit 12.9 (`nvcc` under `/usr/local/cuda-12.9/bin`), disk free 36 GiB. Existing `/home/ubuntu/venvs/sglang-3090` and old repository are untouched. New venv `/home/ubuntu/venvs/sglang-v1.0-m02`; official editable dependency install is active at background task `bg_f75c61ec85a23a5e`, compiling official `sglang-server` Rust extension with LTO (CPU busy, no error output, 36 GiB free). Keep full official build unless concrete failure/resource threat; do not substitute an incomplete no-Rust install.
- No GPU work or service started. After install, validate the isolated official environment, then port required Gemma4 config/model dispatch and L1 integrations in dependency order.

## Remaining
Bootstrap the official release environment; perform minimal build/kernel/service checks; inspect/retain upstream implementations; port only missing L1 functionality in dependency order; validate and benchmark; keep this task/report current and push small commits. Project-exclusive GPU lock required for all GPU workload wrappers. Do not stage any old-repo file into this new repository.
