#!/usr/bin/env bash
# T020 — bounded NCU ApplicationReplay runs that measure the *actual* DRAM traffic
# of the decode kernels, so the report can separate effective (logical bytes /
# time) bandwidth from real device bandwidth.
#
#   ncu_dram.sh lm_head    # dequantise + bf16 GEMM of the tied head
#   ncu_dram.sh attn_gemm  # sliding/full decode attention + Humming W4A16 GEMM
#
# Reuses the T018 runner (application replay only, cudaProfilerStart/Stop region,
# dedicated GPU lock). No deployment code is modified; the metrics are counters.
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-hicache
T018=$ROOT/control/gemma4-12b-qat-gguf-compact/runs/t018_run_ncu.sh
DATA=/data/sglang-hicache/gemma4-12b/runs/t020/ncu
WHICH=${1:?lm_head|attn_gemm}
CTX=${CTX:-1024}
BS=${BS:-32}
mkdir -p "$DATA"

export T020_NO_GRAPH=1
export T018_NO_GRAPH=1
export T018_METRICS="dram__bytes_read.sum,dram__bytes_write.sum,gpu__time_duration.sum"
export T018_REPLAY_MODE=application

case "$WHICH" in
  lm_head)
    KERNELS='regex:dequantize_block_q6_K|ampere_bf16_s16816gemm|softcap_inplace_logits'
    COUNT=${COUNT:-6}
    ;;
  attn_gemm)
    KERNELS='regex:_fwd_grouped_kernel_stage1|_fwd_kernel_stage2|humming'
    COUNT=${COUNT:-8}
    ;;
  *) echo "unknown target $WHICH" >&2; exit 2 ;;
esac

export T018_KERNEL_FILTER="$KERNELS"
export T018_LAUNCH_COUNT="$COUNT"

exec bash "$T018" "$DATA/$WHICH.csv" \
  --stage decode --batch "$BS" --decode-context "$CTX" \
  --arm humming --attn triton --profile-region \
  --out "$DATA/$WHICH-driver.json"
