# M02 current-v1 diagnostic execution status

Date: 2026-12-07 UTC. Branch `v1.0-3090-gemma4`, HEAD remains `be70dbf3086c2be903635a0dbc8d61407ec3f9c4`.

## Environment and SM86 kernel

- Official v1.0.0 pins: Torch 2.14.1, `sglang-kernel==0.4.11`, FlashInfer 0.7.4/cu13, Humming 0.1.18, TileLang 0.1.12, Transformers 5.19.0. Isolated `/home/ubuntu/venvs/sglang-v1.0-m02`: Python 3.12.3, Torch `2.14.1+cu130`, CUDA runtime 13.0, RTX 3090 SM86. CUDA availability verified true.
- Official wheel supplies only `sm100/common_ops.abi3.so`; not an SM86 GGUF kernel. Rejected foreign SM86 candidate SHA `a243094f...a252`: undefined `mscclpp_init_context` symbol (Torch ABI mismatch); never used.
- Reconciled isolated pip nvcc/CRT/NVVM to CUDA 13.0.88, recovered `nvidia-cuda-runtime==13.0.96`, and created self-owned Toolkit overlay `/home/ubuntu/workspaces/3rdparty/.s3-build/cuda13-toolkit-overlay`. No system driver/toolkit or old HiCache env/worktree changes.
- Added a diagnostic `SGL_KERNEL_BUILD_SM86_GGUF_ONLY` option and GGUF registration shim in official AOT source. Build output `/home/ubuntu/workspaces/3rdparty/.s3-build/sgl-kernel-v1m02-sm86-gguf/sm86/common_ops.so`, SHA256 `4e8c8618a2762756f56352a4827a662120008ac2662952b3b56e80d9f633f9e0`; target venv imports it via explicit fail-closed path. `runs/kernel-build-20261207/sm86-kernel-oracle.json`: real CUDA `ggml_dequantize` vs independent `gguf.quants.dequantize`: Q4_0 max abs `4.58e-5`; Q6_K exact for 3×256. Invalid random packed scale bytes were excluded from oracle fixture.

## Model service and correctness

- Bounded wrapper-owned-lock run `runs/load-20261207T042647Z/`, diagnostic captures under `runs/runtime-probe-20261207T041927Z/final-eager-042647Z/`. Exact SM86 binary path was explicitly set; server started and completed model load. 7.27 GB weights; Full=1,146,880, SWA=40,960; CUDA decode graph capture bs1–32 succeeded. Service/wrapper exited and cleaned up.
- Deterministic request `The capital of France is`, max 8, returned `01111111`, token IDs `[236771,236770×7]`. Model correctness **FAIL**, not accepted.
- Probe captured 48 layer inputs/outputs and full 262,144-wide logits for several scheduled batches. However its recorded `input_ids` are all zero padding (while actual request appears in a separate final snapshot), and positions/histories were not correctly associated. Do not use these captures for RCA. Probe is diagnostic-only; graph capture guard skips copy/write during capture.
- Next required: fix probe to retain true request IDs/positions and layer/logit ownership (reuse patterns from HiCache T021.2 diagnostic hooks), then run fixed ID histories with exact MMVQ/MMQ/dequant routing, loaded qtype/shard inventory, Prefill/eager Decode/Graph Replay comparison. Existing cross-engine comparisons remain non-causal.

## WIP, checks, blockers

- Uncommitted changes: AOT CMake diagnostic option/shim, fail-closed `SGLANG_KERNEL_COMMON_OPS_PATH` loader, gated exact-linear oracle and runtime probe, Gemma4 hooks, run wrapper AOT path/hash record, oracle runner and run evidence. `py_compile`, `git diff --check`, `bash -n`, embedding 2 tests, name-map script, SWA-floor 1 test passed after edits.
- Several exploratory configure/build failures are retained under `runs/kernel-build-20261207/`; final successful artifacts and attempts are in `intent.txt`.
- No Humming/CTA2/fused-head/FA2/quality/performance acceptance performed: gated by unresolved correctness. No commit or push made; HEAD unchanged on `v1.0-3090-gemma4`, origin remains `https://github.com/charleslai2000/sglang.git`. Old HiCache worktree modifications preserved.
- Verify final GPU idle/port/lock cleanup before any new workload. Commit/push after probe associations and diagnostic hooks are reviewed; do not claim migration acceptance.
