# L3 asynchronous prefetch and GPU-compute overlap

Status: COMPLETE WITH LIMITATIONS (2026-12-14); temporal GPU activity overlap observed in one bounded diagnostic; hidden wait, causal benefit, and tracing perturbation NOT VERIFIED.

## Goal

From fixed baseline `7c7f706755065262922cf0f34d2c1aec943ce03b` on `v1.0-3090-gemma4`, establish whether native Extent L3 asynchronous prefetch is hidden by concurrent GPU compute in the current Gemma4 12B serving configuration. Rebuild and exercise the committed `kvcacheio_aux.so` recipe, compare a matched L2-hit control with an L3-only native-prefetch recovery, and construct a same-run RID timeline from L3 query/read through Host-ready, admission, H2D, first dependent forward, and completion. Quantify only directly supported hidden wait and TPOT effects; attribute significant latency to evidence-backed bottlenecks. Commit/push owned code changes and review artifacts without altering prior RC1/RC2 tags or baseline-to-RC2 evidence.

## Scope and constraints

- Work only in `/home/ubuntu/workspaces/3rdparty/sglang-1.0`, branch `v1.0-3090-gemma4`; the exact experimental source baseline is `7c7f706755065262922cf0f34d2c1aec943ce03b`. Keep `../sglang-hicache` read-only and use prior T004 only as method/evidence reference.
- Preserve unrelated working-tree modifications and untracked artifacts; explicitly select task-owned files for any commit. Do not touch M02/M03 compute, cache ownership, allocator, scheduler, reclaim policy, or the completed M06 matrix.
- GPU execution requires `/tmp/f1-r16b-gpu-exclusive.lock`, bounded wrappers with durable artifacts, full preflight and cleanup. No duplicate workload. Do not claim buffered IO as physical-media IO.
- Preserve RC1 and RC2 tag identities; do not move tags or rewrite history. Keep RC2 production diff at `/data/tmp/l3-async-prefetch-overlap-20261212/cd0e-to-rc2-production.diff`; verify its fixed hash and include it in the final review bundle.
- Limit code changes to necessary low-overhead, opt-in observability or test harness support; default behavior and production scheduling remain unchanged. Do not implement Ready Horizon, speculative policy, or Rust IO restructuring.
- Report limitations and negative/ambiguous results; successful request completion is not proof of GPU overlap or correctness.

## Completion

1. Build the auxiliary transfer-operator library from the committed recipe at this baseline; verify input identities, output hash and parent/spawn loading, and run a real bounded CUDA transfer exercise using its registered op(s).
2. Run a matched L2-resident-hit control and L3-only native-prefetch recovery under frozen Gemma4 12B production settings, same fixture/workload/order and explicit L2-vs-L3 residency proof.
3. Produce exact same-run RID joins for L3 query and IO, Host-ready, admission, H2D submission/completion, first GPU forward that depends on the restored KV, and request token timing. Resolve dependencies using explicit operation/stream/event identity or mark them unverified; never infer from temporal proximity alone.
4. Quantify actual L3 wait hidden behind GPU compute and matched TPOT differences with sufficient repeated observations and uncertainty. Attribute significant latency to measured stages and identify profiler/instrumentation perturbation.
5. Preserve raw artifacts under `/data/tmp/l3-async-prefetch-overlap-20261212/`; integrate concise method/results and fixed review diff paths into durable repository documentation. Commit and push only reviewed task-owned changes. (Complete; see commits recorded in `runs/T001-CLOSEOUT-20261214.md`.)
6. Final review bundle includes a reproducible binary-safe diff against fixed commit/tag identities (including the pre-existing `cd0e→RC2 production.diff`), hashes, source identities, run IDs, limitations, cleanup/resource status and local worktree disposition. (Complete; see `/data/tmp/l3-async-prefetch-overlap-20261212/review-bundle-20261214/` and its NVTX attribution addendum.)
