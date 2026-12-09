#!/usr/bin/env bash
# Production-capacity FP8 E5M2 serving probe for decode-graph replay, Radix reuse,
# and bounded concurrent generation; owns and reaps its server process tree.
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-1.0
VENV=/home/ubuntu/venvs/sglang-v1.0-m02
MODEL=/data/sglang-hicache/gemma4-12b/model
GGUF=$MODEL/gemma-4-12b-it-qat-q4_0.gguf
LOCK=/tmp/f1-r16b-gpu-exclusive.lock
PORT=${PORT:-30586}
OUT=${OUT:-$ROOT/control/sglang-1.0-gemma4-12b-l1-migration/runs/fp8-features-$(date -u +%Y%m%dT%H%M%SZ)}
mkdir -p "$OUT"
exec 9>"$LOCK"; flock -n 9 || { echo GPU_LOCK_BUSY; exit 75; }
if ss -ltnp | grep -q ":$PORT\\b"; then echo "PORT_BUSY $PORT"; exit 91; fi
printf 'start=%s\nhead=%s\nmodel=%s\nport=%s\nlock=%s\nmem_fraction_static=0.96\nmax_total_tokens=1146880\nswa_requested=40960\nkv=fp8_e5m2\ndecode_graph=full; max_bs=32\nradix=enabled\nmax_running_requests=32\nexpected=all requests HTTP 200; repeated-prefix cached_tokens positive; concurrent outputs recorded; owned service/process tree stopped; lock released\n' "$(date -Is)" "$(git -C "$ROOT" rev-parse HEAD)" "$GGUF" "$PORT" "$LOCK" >"$OUT/intent.txt"
printf 'gpu_before=%s\n' "$(nvidia-smi --query-gpu=memory.used,utilization.gpu --format=csv,noheader | tr '\n' ';')" >>"$OUT/intent.txt"
export PYTHONNOUSERSITE=1 PYTHONPATH="$ROOT/python/sglang/kernels/aot/python:$ROOT/python"
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
CUDA=/home/ubuntu/venvs/sglang-v1.0-m02/lib/python3.12/site-packages/nvidia/cu13
export LD_LIBRARY_PATH="/home/ubuntu/venvs/sglang-v1.0-m02/lib/python3.12/site-packages/tvm_ffi/lib:/home/ubuntu/venvs/sglang-v1.0-m02/lib/python3.12/site-packages/torch/lib:$CUDA/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export SGLANG_KERNEL_COMMON_OPS_PATH=/home/ubuntu/workspaces/3rdparty/.s3-build/sgl-kernel-v1m02-sm86-gguf/sm86/common_ops.so
export SGLANG_GEMMA4_SWA_POOL_TOKENS=40960 SGLANG_GGUF_HUMMING=1 SGLANG_HUMMING_DECODE_TUNING=cta2
export SGLANG_GGUF_FUSED_Q6K_HEAD=1 SGLANG_GGUF_EXACT_LINEAR=0 SGLANG_FA2_RAGGED_EXTEND=0
unset SGLANG_GGUF_HUMMING_MEM_SNAPSHOT SGLANG_GGUF_RUNTIME_PROBE_DIR SGLANG_T0212_LOGITS_DUMP_DIR SGLANG_GGUF_HUMMING_AUDIT || true
/usr/bin/timeout --signal=TERM --kill-after=45s 3600s "$VENV/bin/python" -m sglang.launch_server \
 --model-path "$GGUF" --tokenizer-path "$MODEL" --served-model-name gemma4-12b --host 127.0.0.1 --port "$PORT" \
 --tp-size 1 --device cuda --kv-cache-dtype fp8_e5m2 --attention-backend triton --mem-fraction-static 0.96 \
 --max-total-tokens 1146880 --context-length 32768 --max-running-requests 32 --swa-full-tokens-ratio 0.8 \
 --cuda-graph-backend-decode full --cuda-graph-max-bs-decode 32 --disable-prefill-cuda-graph \
 --chunked-prefill-size 2048 --trust-remote-code --load-format gguf --skip-server-warmup \
 >"$OUT/server.log" 2>&1 &
SPID=$!
printf 'wrapper_pid=%s\n' "$SPID" >>"$OUT/intent.txt"
cleanup(){ local rc=$?; set +e; kill -TERM -- -"$SPID" 2>/dev/null || kill -TERM "$SPID" 2>/dev/null; wait "$SPID" 2>/dev/null; printf 'end=%s\nwrapper_exit=%s\ngpu_after=%s\n' "$(date -Is)" "$rc" "$(nvidia-smi --query-gpu=memory.used,utilization.gpu --format=csv,noheader | tr '\n' ';')" >>"$OUT/intent.txt"; }
trap cleanup EXIT INT TERM
READY=0
for _ in $(seq 1 900); do
 if curl -fsS --max-time 2 "http://127.0.0.1:$PORT/health" >"$OUT/health.json" 2>/dev/null; then READY=1; break; fi
 kill -0 "$SPID" 2>/dev/null || break
 sleep 1
done
if (( ! READY )); then echo readiness_failed >"$OUT/status.txt"; exit 1; fi
curl -fsS "http://127.0.0.1:$PORT/server_info" >"$OUT/server-info.json"
"$VENV/bin/python" - "$PORT" "$OUT/results.json" "$ROOT/control/sglang-1.0-gemma4-12b-l1-migration/runs/gguf-standard-20261209T071500Z/prompts.json" <<'PY'
import concurrent.futures,json,sys,time,urllib.request
port,out_path,prompt_path=sys.argv[1:]
ids=json.load(open(prompt_path))[0]['prompt_ids']
def request(rid):
 body={'rid':rid,'input_ids':ids,'sampling_params':{'temperature':0,'top_k':1,'max_new_tokens':8},'return_token_ids':True}
 req=urllib.request.Request(f'http://127.0.0.1:{port}/generate',data=json.dumps(body).encode(),headers={'Content-Type':'application/json'})
 t=time.monotonic()
 with urllib.request.urlopen(req,timeout=600) as r: ans=json.load(r)
 return {'rid':rid,'status':200,'elapsed_s':time.monotonic()-t,'output_ids':ans.get('output_ids'),'text':ans.get('text'),'meta_info':ans.get('meta_info')}
# Identical prompt, new request IDs: first should prefill, later requests should hit Radix cache.
sequential=[request(f'radix-{i}') for i in range(3)]
# A simultaneous four-way request wave exercises continuous batching and graph buckets.
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
 concurrent=list(pool.map(request,[f'concurrent-{i}' for i in range(4)]))
result={'sequential_reuse':sequential,'concurrent_wave':concurrent,
        'sequential_cached_tokens':[r['meta_info'].get('cached_tokens') for r in sequential],
        'concurrent_successes':sum(r['status']==200 for r in concurrent),
        'concurrent_identical_output_ids':len({tuple(r['output_ids'] or []) for r in concurrent})==1}
json.dump(result,open(out_path,'w'),indent=2)
print(json.dumps({'sequential_cached_tokens':result['sequential_cached_tokens'],'sequential_ids':[r['output_ids'] for r in sequential],'concurrent_successes':result['concurrent_successes'],'concurrent_identical_output_ids':result['concurrent_identical_output_ids'],'concurrent_ids':[r['output_ids'] for r in concurrent]},indent=2),flush=True)
PY
curl -fsS "http://127.0.0.1:$PORT/server_info" >"$OUT/server-info-after.json"
printf 'ready_and_requests_passed\n' >"$OUT/status.txt"
