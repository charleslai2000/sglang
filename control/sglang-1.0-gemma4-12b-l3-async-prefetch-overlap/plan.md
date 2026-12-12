# Plan — L3 asynchronous prefetch overlap

Status: ACTIVE; GPU experiment not yet launched.

## Baseline and inherited state
- Exact baseline `7c7f706755065262922cf0f34d2c1aec943ce03b`, branch `v1.0-3090-gemma4`; branch initially matched `origin/v1.0-3090-gemma4`.
- Existing unrelated M02/L1 changes and many untracked run artifacts predate this task. Preserve them; stage only explicitly reviewed paths.
- GPU is RTX 3090, 1 MiB allocated/0%; designated lock path `/tmp/f1-r16b-gpu-exclusive.lock` exists and was available at preflight. No service/profiler process or candidate ports were active.
- T004 legacy references are read-only. Strongest method example is `T004-PIPELINE-NSYS-L0-20261019T230401Z.md`: same-run request RID→operation/node ID→scheduler iteration→Nsight runtime/kernel events; it explicitly does not overclaim the unidentified first dependent kernel. The older mechanism pairs lacked the per-RID GPU dependency edge and cannot satisfy this task.
- Existing `kvcacheio_aux` source recipe: `control/sglang-1.0-gemma4-12b-l3-extent-migration/runs/kvcacheio-aux/`. First fresh build SHA `5ac329de…e0a1` linked CUDA 12.9 while Torch was cu13; three transfer attempts segfaulted in libcuda (exit 139). Recipe now selects a single cu13 toolkit and adds required Python/FlashInfer headers. Clean rebuild with the null-stream guard at `/data/tmp/l3-async-prefetch-overlap-20261212/aux-rebuild-cuda13-nullstream-20261212T194000Z/` completed (SHA `68100ccdeba58f9b7dc8ba104aaa38a494885b0011947aa1bbab35e288748ce9`, NEEDED libcudart.so.13, compiler/header/toolkit 13.0); parent/spawn registration passes. CUDA 13 rejects legacy NULL stream for batch copy; the narrow fallback guard was exercised successfully, and exact K/V comparison passed for the bounded 128-byte oracle. See run artifacts and `cuda-batch-api-audit.md`.
- Fixed inherited diff exists at `/data/tmp/l3-async-prefetch-overlap-20261212/cd0e-to-rc2-production.diff`, SHA256 `32b1524c84fe97cf48e8fbbf370d5d82e51b2d094b37312325e9c8460c324744`.

## Decisive frontier
1. Capture exact source/worktree state and create a task-owned run folder/intent in `/data/tmp`; inspect active production recipe, model config, fixture and T004 telemetry joins. Rebuild aux library in a fresh build directory from committed inputs; record exact environment and hashes, verify operator registration in parent/spawn and invoke a bounded CUDA oracle/transfer exercise.
2. Implement the smallest default-off trace hooks needed to join restore operation identity through H2D to the first dependent forward. Add focused tests and ensure no scheduler policy change. If exact dependency cannot be exposed without invasive behavior changes, stop that attribution path and report a concrete blocker while continuing the controlled L2/L3 performance comparison and available stage tracing.
3. Build bounded, reaped run wrappers for matched L2-hit control and L3-only recovery. Use identical saved prompt/token IDs, concurrency and request order; prove residency source independently. Capture cache event/RID timestamps, H2D event/operation IDs, request token timestamps and compatible Nsight CUDA/NVTX/L0 evidence if the installed toolchain supports it. Profile overhead must be measured separately.
4. Analyze joined runs and repeated unprofiled TPOT observations; distinguish end-to-end latency, transfer service, compute overlap, and buffered I/O. Never infer hidden wait from stage durations without a matched dependency edge.
5. Commit/push only task-owned instrumentation/tests and concise evidence report. Produce a fixed-identity diff to `/data/tmp/...`; include `/data/tmp/.../cd0e-to-rc2-production.diff` and verify all hashes/paths. Recheck tags and synchronize branch without sweeping existing worktree artifacts.

## Tasks
- T001 is the sole active task and covers recipe rebuild, instrumentation, matched runs, analysis, integration and review bundle.
