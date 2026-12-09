#!/usr/bin/env bash
# Bounded FP8 E5M2 production configuration capacity qualification; starts and
# stops its own server after capturing allocation evidence and a finite smoke.
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-1.0
VENV=/home/ubuntu/venvs/sglang-v1.0-m02
MODEL=/data/sglang-hicache/gemma4-12b/model
GGUF=$MODEL/gemma-4-12b-it-qat-q4_0.gguf
LOCK=/tmp/f1-r16b-gpu-exclusive.lock
PORT=${PORT:-30582}
OUT=${OUT:-$ROOT/control/sglang-1.0-gemma4-12b-l1-migration/runs/fp8-capacity-$(date -u +%Y%m%dT%H%M%SZ)}
mkdir -p "$OUT"
exec 9>"$LOCK"; flock -n 9 || { echo "GPU_LOCK_BUSY $LOCK" >&2; exit 75; }
if ss -ltnp | grep -q ":$PORT\\b"; then echo "PORT_BUSY $PORT" >&2; exit 91; fi
printf 'start=%s\nhead=%s\nmodel=%s\nport=%s\nmem_fraction_static=0.96\nmax_total_tokens=1146880\nSWA_requested=40960\nkv_cache_dtype=fp8_e5m2\n' "$(date -Is)" "$(git -C "$ROOT" rev-parse HEAD)" "$GGUF" "$PORT" >"$OUT/intent.txt"
printf 'gpu_before=%s\n' "$(nvidia-smi --query-gpu=memory.used,utilization.gpu --format=csv,noheader | tr '\n' ';')" >>"$OUT/intent.txt"
export PYTHONNOUSERSITE=1 PYTHONPATH="$ROOT/python/sglang/kernels/aot/python:$ROOT/python"
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
CUDA=/home/ubuntu/venvs/sglang-v1.0-m02/lib/python3.12/site-packages/nvidia/cu13
export LD_LIBRARY_PATH="/home/ubuntu/venvs/sglang-v1.0-m02/lib/python3.12/site-packages/tvm_ffi/lib:/home/ubuntu/venvs/sglang-v1.0-m02/lib/python3.12/site-packages/torch/lib:$CUDA/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export SGLANG_KERNEL_COMMON_OPS_PATH=/home/ubuntu/workspaces/3rdparty/.s3-build/sgl-kernel-v1m02-sm86-gguf/sm86/common_ops.so
export SGLANG_GEMMA4_SWA_POOL_TOKENS=40960 SGLANG_GGUF_HUMMING=1 SGLANG_HUMMING_DECODE_TUNING=cta2
export SGLANG_GGUF_FUSED_Q6K_HEAD=1 SGLANG_GGUF_EXACT_LINEAR=0 SGLANG_FA2_RAGGED_EXTEND=0
# Acceptance run: explicitly no tensor dumps, memory snapshots, or runtime probes.
unset SGLANG_GGUF_HUMMING_MEM_SNAPSHOT SGLANG_GGUF_RUNTIME_PROBE_DIR SGLANG_T0212_LOGITS_DUMP_DIR SGLANG_GGUF_HUMMING_AUDIT || true
/usr/bin/timeout --signal=TERM --kill-after=30s 3600s "$VENV/bin/python" -m sglang.launch_server \
 --model-path "$GGUF" --tokenizer-path "$MODEL" --served-model-name gemma4-12b --host 127.0.0.1 --port "$PORT" \
 --tp-size 1 --device cuda --kv-cache-dtype fp8_e5m2 --attention-backend triton --mem-fraction-static 0.96 \
 --max-total-tokens 1146880 --context-length 32768 --max-running-requests 32 --swa-full-tokens-ratio 0.8 \
 --cuda-graph-backend-decode full --cuda-graph-max-bs-decode 32 --disable-prefill-cuda-graph \
 --chunked-prefill-size 2048 --trust-remote-code --load-format gguf --skip-server-warmup \
 >"$OUT/server.log" 2>&1 &
SPID=$!
cleanup(){ set +e; kill -TERM -- -"$SPID" 2>/dev/null || kill -TERM "$SPID" 2>/dev/null; wait "$SPID" 2>/dev/null; }
trap cleanup EXIT INT TERM
READY=0
for _ in $(seq 1 900); do
  if curl -fsS --max-time 2 "http://127.0.0.1:$PORT/health_generate" >"$OUT/health.json" 2>/dev/null; then READY=1; break; fi
  kill -0 "$SPID" 2>/dev/null || break
  sleep 1
done
if (( ! READY )); then echo readiness_failed >"$OUT/status.txt"; exit 1; fi
curl -fsS "http://127.0.0.1:$PORT/server_info" >"$OUT/server-info.json"
# One short request confirms the exact loaded service is usable without affecting capacity sizing.
"$VENV/bin/python" - "$PORT" "$OUT/smoke.json" <<'PY'
import json,sys,urllib.request
port=sys.argv[1]
body={'input_ids':[2,105,2364,107,3689,563,236743,236770,236832,2915,236743,236778,236810,236881,23097,1186,506,1548,236761,106,107,105,4368,107,100,45518,107,101],'sampling_params':{'temperature':0,'top_k':1,'max_new_tokens':8},'return_token_ids':True}
req=urllib.request.Request(f'http://127.0.0.1:{port}/generate',data=json.dumps(body).encode(),headers={'Content-Type':'application/json'})
with urllib.request.urlopen(req,timeout=300) as r: ans=json.load(r)
json.dump(ans,open(sys.argv[2],'w'),indent=2)
print(json.dumps({'text':ans.get('text'),'output_ids':ans.get('output_ids'),'meta_info':ans.get('meta_info')},default=str),flush=True)
PY
printf 'end=%s\ngpu_ready=%s\n' "$(date -Is)" "$(nvidia-smi --query-gpu=memory.used,utilization.gpu --format=csv,noheader | tr '\n' ';')" >>"$OUT/intent.txt"
echo ready_and_smoke_passed >"$OUT/status.txt"
