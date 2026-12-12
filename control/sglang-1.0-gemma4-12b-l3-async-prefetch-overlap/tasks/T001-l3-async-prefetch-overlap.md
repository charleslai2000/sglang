# T001 — L3 asynchronous prefetch and GPU-compute overlap

Status: ACTIVE

## Work area
`/home/ubuntu/workspaces/3rdparty/sglang-1.0`; artifacts/review in `/data/tmp/l3-async-prefetch-overlap-20261212/`.

## Objective
At baseline `7c7f706755065262922cf0f34d2c1aec943ce03b`, rebuild and actually use the committed `kvcacheio_aux.so` recipe, compare matched L2-hit and L3-only native-prefetch recovery for Gemma4 12B, trace the restored RID through first dependent forward using T004-style same-run identity joins, quantify hidden wait and TPOT, explain material latency, and publish reproducible fixed-identity review diffs.

## Inputs
- `../goal.md` and `../plan.md`.
- M04 source/build record, RC2 closeout and M06 report; preserve their identities/results.
- Read-only T004 source artifacts under `../sglang-hicache/control/queued-prefetch-host-ready/runs/T004-FALCON-20261016/`; especially the 2026-10-19 L0 ledger and analysis caveats.
- Fixed `cd0e→RC2` production diff at `/data/tmp/l3-async-prefetch-overlap-20261212/cd0e-to-rc2-production.diff`, SHA256 `32b1524c84fe97cf48e8fbbf370d5d82e51b2d094b37312325e9c8460c324744`.

## Completion
- Rebuild exact aux source from committed recipe; record build environment, input/output hashes, parent+spawn registration and a real CUDA operation test.
- Capture matched L2-hit vs L3-only native-prefetch runs using fixed inputs/config/order and prove actual cache source per RID.
- Provide same-run RID→L3 operation/read→Host-ready→admission→H2D→first dependent GPU forward→completion timeline, with explicit ID joins. Unresolved edges remain `NOT_VERIFIED`.
- Quantify actually hidden L3 wait and paired TPOT effects, including sample variability and profiling perturbation; attribute significant delay with evidence.
- Store raw artifacts and durable concise report; commit/push task-owned changes only, preserve unrelated work; fixed-baseline/tag diffs with hashes include inherited production diff.
- Confirm GPU/service cleanup, branch/tag identities, remote synchronization, and final worktree disposition.

## Result
The first auxiliary rebuild at `/data/tmp/l3-async-prefetch-overlap-20261212/aux-rebuild-20261212T193000Z/` (SHA256 `5ac329de…e0a1`) passed parent/spawn registration but linked CUDA 12.9 in a Torch cu13 process. Three direct transfer calls on that binary segfaulted inside `libcuda` (exit 139); no transfer correctness is inferred from those runs. The recipe now selects one cu13 toolkit for both CMake discovery paths and includes Python/FlashInfer headers. A clean rebuild at `/data/tmp/l3-async-prefetch-overlap-20261212/aux-rebuild-cuda13-nullstream-20261212T194000Z/` completed (404,704 bytes, SHA256 `68100ccdeba58f9b7dc8ba104aaa38a494885b0011947aa1bbab35e288748ce9`), config/header/compiler 13.0, `NEEDED libcudart.so.13`; parent/spawn registration passes. CUDA 13 documentation prohibits the legacy NULL stream for `cudaMemcpyBatchAsync`; the test's default current stream caused `invalid argument`, so a narrow fallback guard was added and the exact byte oracle then passed for K and V (128 bytes), with `cudaDeviceSynchronize` and exact equality. Transfer correctness for this bounded oracle is now verified. Artifacts and prior failures are preserved in the run folders and `cuda-runtime-diagnostic.md`. Process exited; GPU 1 MiB/0%, lock available.

The CMake recipe change and null-stream fallback source edit are local and uncommitted. The focused asymmetric Host-pool suite ran under the task's CUDA 13 Torch using a minimal pytest overlay: direct `page_first_direct` roundtrips passed for fp16 and bf16 (2 passed); two unrelated `page_first` kernel-backend MLA cases failed because the separately provisioned GGUF `common_ops.so` lacks `transfer_kv_all_layer_mla_lf_pf`. The direct cases specifically exercise the new fallback through production pool methods for both dtypes. Full log: `/data/tmp/l3-async-prefetch-overlap-20261212/aux-rebuild-cuda13-nullstream-20261212T194000Z/pytest-kvcacheio-direct-final.log`. CUDA oracle remains focused evidence, not production serving qualification.

## Trace implementation update
The opt-in `SGLANG_DEBUG_HICACHE_TRANSFER_TRACE` (`EnvBool(False)`) hooks are now present locally. Current WIP commit `ccebc72d40c0b621b27e9ad1b84457f75c5614ca` is pushed to `origin/v1.0-3090-gemma4`; an `envs` import oversight was caught by the expanded request-ID suite and is fixed in the still-local follow-up edit pending its WIP update. Storage prefetch carries the exact `CacheRequestHandle`; query, worker read, and Extent `batch_get` logs include RID/attempt/operation identity. Extent's existing `[P3] extent_read` line is preserved and remains clearly distinct from `l3_extent_read`; the latter explicitly marks `buffered=true` and only reports backend batch reads, not physical media activity. Admission and Host-ready are separately labeled. Host→Device merged batches retain member `CacheOperation` objects through the completion ACK. CUDA layer-event enqueue records, forward `wait_until` enqueue records, H2D submit and synchronized ACK completion records carry operation/RID, producer ID, and stable in-process event IDs for the dependency edge. Consumer RID labels refer to the complete active schedule batch; first-dependent RID membership must still be joined against H2D operation IDs and event IDs. No `wait_event`/synchronize probe was added to the forward path. The separate event enqueue logs were added after the focused H2D identity regression; re-run that test after any further edits. Trace is default-off.

Focused H2D identity regression passed: `PYTHONPATH=python /home/ubuntu/venvs/sglang-3090/bin/python -m pytest -q test/registered/unit/mem_cache/test_hicache_load_back_timing.py -k trace_load_ack_preserves_operation_identity` → `1 passed, 3 deselected`. Python compileall and `git diff --check` pass. The Extent trace unit test and controller request-ID suite run under M02 when `test-deps-pytest` is added to `PYTHONPATH`; the pinned M02-installed `sgl_kernel` exposes the needed int8/MoE APIs and loads the SM86 GGUF ops plus aux transfer registrations. Combined focused suites passed: `test_hicache_load_back_timing.py`, `test_hicache_controller_request_id_unit.py`, and `test_extent_file_backend_unit.py` → 155 passed, 1 skipped. The Extent file alone also passed 143/1. One initial controller run found and then verified the fix for a missing `envs` import. Ruff remains unavailable in M02.

Inspection indicates MHA/MLA pools enqueue per-layer `wait_event` dependencies from the forward stream; logs at that call boundary are explicitly event enqueue, not CPU blocking or GPU completion. First dependent layer/kernel must still be resolved from the same-run trace to the schedule batch and device timeline. Check actual emitted event-ID consistency before interpreting overlap.

## Remaining
- The null-stream fallback guard is built into the attested cu13 auxiliary binary; the actual transfer oracle reached `op_returned`, synchronized, and verified exact K/V equality (128 copied bytes). Guarded direct-transfer correctness for the bounded case is PASS. This does not qualify production service behavior or complete the overlap investigation.
- The default-off trace is locally syntax-checked; focused H2D identity regression and direct Extent backend trace execution passed. Full pytest collection for Extent and controller identity suites remains unavailable because of missing provisioned `sgl_kernel` APIs; do not conflate that with the focused passes.
- Matched L2/L3 runs, per-RID residency proofs, operation→Host-ready→admission→H2D→first-forward/completion joins, TPOT analysis, report, fixed-identity review bundle, and task-owned commit/push remain outstanding. The `envs` import correction and any further experiment harness/instrumentation must be included in follow-up WIP commits.
- See plan's decisive frontier. Do not claim a pass until completion evidence is joined and reviewed.
