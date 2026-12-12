#!/usr/bin/env bash
# Build the Gemma4 Q4_0 SM86 GGUF production supplemental common_ops library.
# This is an add-on artifact; it does not replace the pinned wheel or its other ops.
set -Eeuo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
REPO_ROOT=$(git -C "$ROOT" rev-parse --show-toplevel)
VENV=${VENV:-/home/ubuntu/venvs/sglang-v1.0-m02}
BUILD_DIR=${BUILD_DIR:-/home/ubuntu/workspaces/3rdparty/.s3-build/sgl-kernel-v1m02-sm86-gguf}
CUDA_TOOLKIT=${CUDA_TOOLKIT:-/home/ubuntu/workspaces/3rdparty/.s3-build/cuda13-toolkit-overlay}
PYTHON=${PYTHON:-$VENV/bin/python}

[[ -x "$PYTHON" ]] || { echo "Python not executable: $PYTHON" >&2; exit 2; }
[[ -d "$CUDA_TOOLKIT/bin" ]] || { echo "CUDA toolkit overlay missing: $CUDA_TOOLKIT" >&2; exit 2; }

TORCH_CMAKE=$($PYTHON -c 'import torch; print(torch.utils.cmake_prefix_path)')
TORCH_CXX11_ABI=$($PYTHON -c 'import torch; print(int(torch._C._GLIBCXX_USE_CXX11_ABI))')
CUDA_VERSION=$($CUDA_TOOLKIT/bin/nvcc --version | awk '/release/ {sub(/,/, "", $6); sub(/^V/, "", $6); print $6}')
[[ "$CUDA_VERSION" == 13.0* ]] || { echo "Expected CUDA 13.0 nvcc, got $CUDA_VERSION" >&2; exit 2; }

CMAKE=${CMAKE:-$VENV/bin/cmake}
[[ -x "$CMAKE" ]] || { echo "CMake not executable: $CMAKE" >&2; exit 2; }
export CUDA_HOME="$CUDA_TOOLKIT" CUDA_PATH="$CUDA_TOOLKIT"
export CMAKE_PREFIX_PATH="$TORCH_CMAKE${CMAKE_PREFIX_PATH:+:$CMAKE_PREFIX_PATH}"
export PATH="$CUDA_TOOLKIT/bin:$PATH"

"$CMAKE" -S "$ROOT" -B "$BUILD_DIR" \
  -DCMAKE_PREFIX_PATH="$CMAKE_PREFIX_PATH" \
  -DCMAKE_CUDA_ARCHITECTURES=86 \
  -DSGL_KERNEL_BUILD_SM86_GGUF_ONLY=ON \
  -DSGL_KERNEL_CXX_STANDARD=20 \
  -DSGL_KERNEL_COMPILE_THREADS="${SGL_KERNEL_COMPILE_THREADS:-8}" \
  -DENABLE_CCACHE=OFF
"$CMAKE" --build "$BUILD_DIR" --target common_ops_sm100_build --parallel "${BUILD_JOBS:-4}"

LIBRARY="$BUILD_DIR/sm86/common_ops.so"
[[ -r "$LIBRARY" ]] || { echo "Build did not produce $LIBRARY" >&2; exit 1; }
printf 'repository=%s\n' "$REPO_ROOT"
printf 'python=%s\n' "$PYTHON"
printf 'torch_version=%s\n' "$($PYTHON -c 'import torch; print(torch.__version__)')"
printf 'cuda_version=%s\n' "$CUDA_VERSION"
printf 'torch_cxx11_abi=%s\n' "$TORCH_CXX11_ABI"
printf 'build_dir=%s\nlibrary=%s\n' "$BUILD_DIR" "$LIBRARY"
printf 'library_sha256=%s\n' "$(sha256sum "$LIBRARY" | awk '{print $1}')"
printf 'startup: export PYTHONNOUSERSITE=1 PYTHONPATH=%q:%q\n' "$ROOT/python" "$REPO_ROOT/python"
printf 'startup: export SGLANG_KERNEL_COMMON_OPS_PATH=%q\n' "$LIBRARY"
