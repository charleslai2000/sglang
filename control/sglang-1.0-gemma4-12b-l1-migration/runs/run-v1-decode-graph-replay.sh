#!/usr/bin/env bash
# Bounded actual decode-graph replay check using an existing frozen long prompt.
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-1.0; VENV=/home/ubuntu/venvs/sglang-v1.0-m02
MODEL=/data/sglang-hicache/gemma4-12b/model; LOCK=/tmp/f1-r16b-gpu-exclusive.lock
PORT=${PORT:-30587}; OUT=${OUT:-$ROOT/control/sglang-1.0-gemma4-12b-l1-migration/runs/graph-replay-$(date -u +%Y%m%dT%H%M%SZ)}
FIX=$ROOT/control/sglang-1.0-gemma4-12b-l1-migration/runs/gguf-quality-20261209T085000Z/results.json
mkdir -p "$OUT"; exec 9>"$LOCK"; flock -n 9 || exit 75
ss -ltnp | grep -q ":$PORT\\b" && { echo PORT_BUSY; exit 91; } || true
printf 'start=%s\nhead=%s\nport=%s\nfixture=%s\npurpose=actual decode CUDA graph replay on frozen 1024-token output; no quality score\n' "$(date -Is)" "$(git -C "$ROOT" rev-parse HEAD)" "$PORT" "$FIX" >"$OUT/intent.txt"
export PYTHONNOUSERSITE=1 PYTHONPATH="$ROOT/python/sglang/kernels/aot/python:$ROOT/python"
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
CUDA=/home/ubuntu/venvs/sglang-v1.0-m02/lib/python3.12/site-packages/nvidia/cu13
export LD_LIBRARY_PATH="/home/ubuntu/venvs/sglang-v1.0-m02/lib/python3.12/site-packages/tvm_ffi/lib:/home/ubuntu/venvs/sglang-v1.0-m02/lib/python3.12/site-packages/torch/lib:$CUDA/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export SGLANG_KERNEL_COMMON_OPS_PATH=/home/ubuntu/workspaces/3rdparty/.s3-build/sgl-kernel-v1m02-sm86-gguf/sm86/common_ops.so
export SGLANG_GEMMA4_SWA_POOL_TOKENS=40960 SGLANG_GGUF_HUMMING=1 SGLANG_HUMMING_DECODE_TUNING=cta2 SGLANG_GGUF_FUSED_Q6K_HEAD=1
export SGLANG_FA2_RAGGED_EXTEND=0; unset SGLANG_GGUF_HUMMING_MEM_SNAPSHOT SGLANG_GGUF_RUNTIME_PROBE_DIR SGLANG_T0212_LOGITS_DUMP_DIR
/usr/bin/timeout --signal=TERM --kill-after=45s 3600s "$VENV/bin/python" -m sglang.launch_server --model-path "$MODEL/gemma-4-12b-it-qat-q4_0.gguf" --tokenizer-path "$MODEL" --served-model-name gemma4-12b --host 127.0.0.1 --port "$PORT" --tp-size 1 --device cuda --kv-cache-dtype fp8_e5m2 --attention-backend triton --mem-fraction-static 0.96 --max-total-tokens 1146880 --context-length 32768 --max-running-requests 32 --swa-full-tokens-ratio .8 --cuda-graph-backend-decode full --cuda-graph-max-bs-decode 32 --disable-prefill-cuda-graph --chunked-prefill-size 2048 --trust-remote-code --load-format gguf --skip-server-warmup >"$OUT/server.log" 2>&1 &
SPID=$!; echo "wrapper_pid=$SPID" >>"$OUT/intent.txt"
cleanup(){ local rc=$?; set +e; kill -TERM -- -"$SPID" 2>/dev/null || kill -TERM "$SPID" 2>/dev/null; wait "$SPID" 2>/dev/null; echo "end=$(date -Is) exit=$rc gpu=$(nvidia-smi --query-gpu=memory.used,utilization.gpu --format=csv,noheader | tr '\n' ';')" >>"$OUT/intent.txt"; }
trap cleanup EXIT INT TERM
ready=0; for _ in $(seq 1 900); do curl -fsS --max-time 2 "http://127.0.0.1:$PORT/health" >"$OUT/health.json" 2>/dev/null && { ready=1; break; }; kill -0 "$SPID" 2>/dev/null || break; sleep 1; done
(( ready )) || { echo readiness_failed >"$OUT/status.txt"; exit 1; }
"$VENV/bin/python" - "$PORT" "$FIX" "$OUT/request.json" <<'PY'
import json,sys,time,urllib.request
port,fixture,out=sys.argv[1:]; row=json.load(open(fixture))['results'][27]
body={'rid':'graph-long-output','input_ids':row['input_ids'],'sampling_params':{'temperature':0,'top_k':1,'top_p':1.0,'min_p':0,'max_new_tokens':1024,'stop':['Question:','<eos>']},'return_token_ids':True}
req=urllib.request.Request(f'http://127.0.0.1:{port}/generate',data=json.dumps(body).encode(),headers={'Content-Type':'application/json'})
t=time.monotonic()
with urllib.request.urlopen(req,timeout=1800) as r: result=json.load(r)
result['wall_s']=time.monotonic()-t; json.dump(result,open(out,'w'),indent=2)
print(json.dumps({'output_tokens':len(result.get('output_ids',[])),'wall_s':result['wall_s'],'finish_reason':result.get('meta_info',{}).get('finish_reason')},indent=2),flush=True)
PY
printf 'request_completed\n' >"$OUT/status.txt"
