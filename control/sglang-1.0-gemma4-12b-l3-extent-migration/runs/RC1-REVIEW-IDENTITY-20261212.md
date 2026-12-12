# RC1 review-baseline identity and source delta

Date: 2026-12-12

This note records object identity and the exact relationship between the white-box review baseline, RC1, and RC2. It does not modify refs or rewrite history.

## Review baseline vs RC1

| Name | Commit | Full tree |
|---|---|---|
| White-box review baseline | `cd0e004d20ebc9f44612e6ac363cb281970de9ed` | `8f99061814a734d368655190b4753012d5439228` |
| RC1 | `6fe2f7149a48208f54de4ed7dabc2c5807998976` | `3e9aa931cfb4a66882aaedcc787eb1a140a3ed0b` |
| RC2 | `5337b5ad006e9f1a142781e92bc736689310c459` | `123362719f4812f9a73ac35729dc3a51a29de54b` |

`cd0e004d20` is **not** an ancestor of RC1: they are distinct commit objects with the same commit metadata/message but different trees. The baseline-to-RC1 tree diff is exactly **2,187 deletions, 27,834 text lines removed, no additions or modifications**. The deletions are limited to generated run evidence under `control/`:

- 2,163 paths under `control/sglang-1.0-gemma4-12b-l1-migration/runs/`, primarily runtime tensor captures (1,818 files from `runtime-probe-20261207T041927Z/final-eager-042647Z/tensors`, 207 under `one-token-20261207T120043Z/runtime-tensors`, 136 under `load-20261209T044732Z/runtime-tensors`), plus run logs and small validation artifacts.
- 10 paths under `control/sglang-1.0-gemma4-12b-l1-cache-migration/runs/`.
- 14 paths under `control/sglang-1.0-gemma4-12b-l3-final-acceptance/runs/`: compressed request-metrics and server logs, including one interrupted Long L2 server log.

This is artifact pruning, not a production-code change. The exact tree comparison does not establish the historical motivation for each individual deleted artifact; this note does not claim a more specific rationale. The commit metadata/message is inherited from the earlier M06 smoke-evidence commit. No commit or tag was moved as part of this verification.

## RC tags and remote identity

Remote fetch into temporary `refs/remotes/verify/*` succeeded. It confirmed the exact remote annotated tag objects matched local objects. A direct `git ls-remote` request was attempted but the TLS handshake terminated; remote object identity is established by the successful fetch, not by that failed command.

| Tag | Annotated tag object (local = fetched remote) | Peeled target | Full target tree |
|---|---|---|---|
| `gemma4-12b-3090-hicache-v2.0-rc1` | `ec5e32632344fc57f93f07c516f545489e1be21a` | `6fe2f7149a48208f54de4ed7dabc2c5807998976` | `3e9aa931cfb4a66882aaedcc787eb1a140a3ed0b` |
| `gemma4-12b-3090-hicache-v2.0-rc2` | `637e0731376afeca8b5d0a86bd9edd19940a6c5f` | `5337b5ad006e9f1a142781e92bc736689310c459` | `123362719f4812f9a73ac35729dc3a51a29de54b` |

The current branch and `origin/v1.0-3090-gemma4` both resolve to RC2 commit `5337b5ad...`.

## Complete production source delta: review baseline to RC2

The versioned production source/test diff is exactly five paths (454 insertions, 154 deletions):

```text
M python/sglang/kernels/aot/CMakeLists.txt
A python/sglang/kernels/aot/build_sm86_gguf.sh
M python/sglang/srt/mem_cache/storage/extent/extent_file_backend.py
M python/sglang/srt/mem_cache/storage/extent/extent_metadata.py
M test/registered/unit/mem_cache/test_extent_file_backend_unit.py
```

- `CMakeLists.txt` and `build_sm86_gguf.sh`: reproducible SM86 supplemental GGUF build/install recipe, separate from the pinned common-ops wheel.
- Extent metadata/backend: chronological WAL visibility replay, checkpoint-generation validation, shared transaction rollback and fail-closed namespace poisoning, allocator prevalidation, and refusal of native writes outside the Python rollback boundary.
- Unit test: replay ordering, group/clear, sync rollback, poisoned namespace, and cross-component failure regression coverage.

An exact binary-safe Git patch for those production paths was generated at `/tmp/cd0e-to-rc2-production.diff` during this verification (884 lines, 41,257 bytes; SHA256 `32b1524c84fe97cf48e8fbbf370d5d82e51b2d094b37312325e9c8460c324744`). It is a reproducible diff artifact, not a second source of truth; regenerate with:

```bash
git diff --binary --full-index cd0e004d20ebc9f44612e6ac363cb281970de9ed 5337b5ad006e9f1a142781e92bc736689310c459 -- python test
```

RC1-to-RC2 production delta is the three Extent/test paths (400 insertions, 151 deletions); the two SM86 build paths were already in RC1. RC2 correctness and real restart-recovery evidence is in `RC2-CLOSEOUT-20261212.md`.

## `kvcacheio_aux.so` source/build provenance

Before this closeout, the build recipe and its support sources existed in the worktree but were untracked; the generated `.so` was also local. The task-local operator implementation/header inputs are already tracked in `python/sglang/kernels/aot/csrc/kvcacheio/transfer.cu` and `python/sglang/kernels/aot/include/sgl_kernel_ops.h`. The untracked support sources and records are being added with this note:

- `runs/kvcacheio-aux/CMakeLists.txt`
- `runs/kvcacheio-aux/register_ops.cpp`
- `runs/kvcacheio-aux/python/sitecustomize.py`
- `runs/kvcacheio-aux/verify_spawn_loading.py`
- `runs/kvcacheio-aux/build-intent.txt`, `build-preflight.txt`, `build-record.md`, `spawn-validation.json`

The CMake recipe now accepts repository and toolchain locations through `SGLANG_ROOT`, `SGLANG_PYTHON`, and `FLASHINFER_INCLUDE_DIR`; FlashInfer headers remain an external provisioned build dependency, not vendored source. The recipe configured and generated successfully into `/tmp/kvcacheio-aux-cmake-verify-20261212` with the recorded CUDA 13.0.88 toolchain; see `build-preflight.txt`. The generated binary under `runs/kvcacheio-aux/build/lib/` is intentionally not versioned. Build record evidence from the earlier build recorded SHA256 `caa4141565b6d766aaf66ec00776f3e279886c7af6885fd57ebfd12ac8a3d5ef`; the currently present binary is SHA256 `fe6c5b4238a4228b45d54f36bb5d772d95c0422ea83071050f85f728b66f4e16`. Because the binary is ignored/untracked and the build log for the current binary is not retained, the current hash identifies the local artifact only and does not have a repository-reproducible source/build attestation. Parent/spawn operator schemas and the production GGUF op are verified in `spawn-validation.json`; this is registration/load evidence, not a GPU transfer invocation or service acceptance.

## Scope limits

- This note identifies Git object/tree differences and the established reasons supported by the tree and build records. It is not a new white-box audit and does not claim to recreate deleted tensor artifacts.
- M06 results and its six-cell matrix were not rerun or changed.
- RC1/RC2 tags and commit history were not modified.
