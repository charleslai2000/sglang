#!/usr/bin/env bash
# T018 NCU ApplicationReplay collection for one Forward shape of the 12B GGUF.
#   usage: t018_run_ncu.sh <out.csv> <driver args...>
# Same contract as the T014 runner: application replay only, profiling bounded by
# the driver's cudaProfilerStart/Stop region, dedicated GPU lock held throughout.
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-hicache
VENV=/home/ubuntu/venvs/sglang-3090
AOT=/data/sglang-hicache/g2-quasar-runs/20261110T-g2-postrope-e5m2-quality/aot-sm86-package
NCU=/usr/local/cuda-12.9/bin/ncu
LOCK=/tmp/f1-r16b-gpu-exclusive.lock
OUT_JSON=$1
shift

KERNELS=${T018_KERNEL_FILTER:-regex:humming|mul_mat|_fwd_kernel|_fwd_grouped_kernel_stage1|merge_state|RMSNorm|FusedAddRMSNorm|act_and_mul|fused_rope|BatchPrefill|batchprefill|SinglePrefill|singleprefill|quantize_q8_1|reduce}
LAUNCH_COUNT=${T018_LAUNCH_COUNT:-80}
SECTIONS=${T018_SECTIONS:-SpeedOfLight ComputeWorkloadAnalysis MemoryWorkloadAnalysis Occupancy LaunchStats WarpStateStats SchedulerStats}

export PYTHONNOUSERSITE=1 SGLANG_GEMMA4_SWA_POOL_TOKENS=${T018_SWA_TOKENS:-40960}
export PYTHONPATH="$AOT:$ROOT/python:$VENV/lib/python3.12/site-packages:$ROOT/python/sglang/kernels/aot/python"
export LD_LIBRARY_PATH="$VENV/lib/python3.12/site-packages/torch/lib:/usr/local/cuda-12.9/lib64"
export SGLANG_CACHE_DIR=/data/sglang-hicache/gemma4-12b/cache
export HF_HOME=/data/sglang-hicache/gemma4-12b/cache/hf-home
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
export SGLANG_HUMMING_USE_F16_ACCUM=0 SGLANG_T011_BF16_PREFIX_BUDGET_MB=128
export SGLANG_GGUF_HUMMING=${SGLANG_GGUF_HUMMING:-1}

exec 9>"$LOCK"
flock -n 9 || { echo GPU_LOCK_BUSY >&2; exit 90; }

SECTION_ARGS=()
if [[ -n ${T018_METRICS:-} ]]; then
  SECTION_ARGS+=(--metrics "$T018_METRICS")
else
  for section in $SECTIONS; do SECTION_ARGS+=(--section "$section"); done
fi

exec sudo -n "$NCU" \
  --replay-mode "${T018_REPLAY_MODE:-application}" \
  --profile-from-start off \
  --target-processes application-only \
  --kernel-name "$KERNELS" \
  --launch-count "$LAUNCH_COUNT" \
  "${SECTION_ARGS[@]}" \
  --print-summary per-kernel \
  --csv \
  --force-overwrite \
  --export "$OUT_JSON" \
  "$VENV/bin/python" "$ROOT/control/gemma4-12b-qat-gguf-compact/runs/t018_forward_driver.py" \
  --profile-region "$@"
