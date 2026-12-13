cmake_minimum_required(VERSION 3.26 FATAL_ERROR)
project(sglang_kvcacheio_aux LANGUAGES CXX CUDA)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)
set(SGLANG_ROOT "${CMAKE_CURRENT_LIST_DIR}/../../../.." CACHE PATH "SGLang repository root")
set(SGLANG_PYTHON "python" CACHE STRING "Python executable for the build environment")
set(FLASHINFER_INCLUDE_DIR "" CACHE PATH "FlashInfer csrc include directory")

execute_process(
  COMMAND "${SGLANG_PYTHON}" -c "import pathlib, torch; print(pathlib.Path(torch.__file__).parent / 'share/cmake')"
  OUTPUT_VARIABLE TORCH_CMAKE_PREFIX
  OUTPUT_STRIP_TRAILING_WHITESPACE
  COMMAND_ERROR_IS_FATAL ANY
)
execute_process(
  COMMAND "${SGLANG_PYTHON}" -c "import sysconfig; print(sysconfig.get_path('include'))"
  OUTPUT_VARIABLE PYTHON_INCLUDE_DIR
  OUTPUT_STRIP_TRAILING_WHITESPACE
  COMMAND_ERROR_IS_FATAL ANY
)
execute_process(
  COMMAND "${SGLANG_PYTHON}" -c "import pathlib, torch; print(pathlib.Path(torch.__file__).resolve().parents[1] / 'nvidia/cu13')"
  OUTPUT_VARIABLE CUDA_TOOLKIT_ROOT
  OUTPUT_STRIP_TRAILING_WHITESPACE
  COMMAND_ERROR_IS_FATAL ANY
)
# Torch's Caffe2 config invokes legacy FindCUDA and may otherwise select the
# system toolkit even when CMAKE_CUDA_COMPILER points at Torch's CUDA runtime.
# Seed both discovery paths before find_package(Torch) so compilation and
# linkage use one CUDA installation.
set(CUDAToolkit_ROOT "${CUDA_TOOLKIT_ROOT}" CACHE PATH "CUDA toolkit matching PyTorch" FORCE)
set(CUDA_TOOLKIT_ROOT_DIR "${CUDA_TOOLKIT_ROOT}" CACHE PATH "CUDA toolkit matching PyTorch" FORCE)
list(PREPEND CMAKE_PREFIX_PATH "${TORCH_CMAKE_PREFIX}")
find_package(Torch REQUIRED)
find_package(CUDAToolkit REQUIRED)

execute_process(
  COMMAND "${SGLANG_PYTHON}" -c "import torch; print(int(torch._C._GLIBCXX_USE_CXX11_ABI))"
  OUTPUT_VARIABLE TORCH_CXX11_ABI
  OUTPUT_STRIP_TRAILING_WHITESPACE
  COMMAND_ERROR_IS_FATAL ANY
)

set(AOT_ROOT "${SGLANG_ROOT}/python/sglang/kernels/aot")
if(NOT FLASHINFER_INCLUDE_DIR)
  message(FATAL_ERROR "Set -DFLASHINFER_INCLUDE_DIR to the provisioned FlashInfer csrc directory")
endif()
add_library(sglang_kvcacheio_aux MODULE
  "${AOT_ROOT}/csrc/kvcacheio/transfer.cu"
  "register_ops.cpp"
)
target_include_directories(sglang_kvcacheio_aux PRIVATE
  "${AOT_ROOT}/include"
  "${AOT_ROOT}/csrc"
  "${FLASHINFER_INCLUDE_DIR}"
  "${FLASHINFER_INCLUDE_DIR}/../csrc"
  "${TORCH_INCLUDE_DIRS}"
  "${PYTHON_INCLUDE_DIR}"
)
target_compile_definitions(sglang_kvcacheio_aux PRIVATE
  _GLIBCXX_USE_CXX11_ABI=${TORCH_CXX11_ABI}
)
target_compile_options(sglang_kvcacheio_aux PRIVATE
  $<$<COMPILE_LANGUAGE:CXX>:-O3>
  $<$<COMPILE_LANGUAGE:CUDA>:-O3;--expt-relaxed-constexpr;--expt-extended-lambda;--threads=1>
)
set_target_properties(sglang_kvcacheio_aux PROPERTIES
  PREFIX ""
  OUTPUT_NAME "sglang_kvcacheio_aux"
  CUDA_ARCHITECTURES 86
  CUDA_STANDARD 20
  CUDA_STANDARD_REQUIRED ON
  LIBRARY_OUTPUT_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/lib"
)
target_link_libraries(sglang_kvcacheio_aux PRIVATE ${TORCH_LIBRARIES} CUDA::cudart CUDA::cuda_driver)

message(STATUS "SGLANG_ROOT=${SGLANG_ROOT}")
message(STATUS "Supplemental registration only: direct KV transfer schemas are paired with v1.0 transfer.cu")
message(STATUS "AOT_ROOT=${AOT_ROOT}")
message(STATUS "Torch C++ ABI=${TORCH_CXX11_ABI}")
