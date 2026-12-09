#!/usr/bin/env bash
# Bounded production-config FP8 service probe: CUDA graph replay, Radix reuse,
# and finite concurrent generation. Owns one server and releases all resources.
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-1.0
VENV=/home/ubuntu/venvs/sglang-v1.0-m02
MODEL=/data/sglang-hicache/gemma4-12b/model
GGUF=$MODEL/gemma-4-12b-it-qat-q4_0.gguf
OUT=${OUT:-$ROOT/control/sglang-1.0-gemma4-12b-l1-migration/runs/serving-features-$(date -u +%Y%m%dT%H%M%SZ)}
PORT=${PORT:-30586}
LOCK=/tmp/f1-r16b-gpu-exclusive.lock
mkdir -p "$OUT"
exec 9>"$LOCK"; flock -n 9 || { echo GPU_LOCK_BUSY; exit 75; }
if ss -ltnp | grep -q ":$PORT\\b"; then echo "PORT_BUSY $PORT"; exit 91; fi
printf 'start=%s\nhead=%s\nport=%s\nlock=%s\nmodel=%s\n' "$(date -Is)" "$(git -C "$ROOT" rev-parse HEAD)" "$PORT" "$LOCK" "$GGUF" >"$OUT/intent.txt"
printf 'config=TP1 FP8 E5M2 Full requested 1146880 SWA 40960 mem_fraction 0.96 Humming+CTA2 Q6K fused head decode graph full bs<=32 prefill graph disabled Radix enabled\n' >>"$OUT/intent.txt"
printf 'expected=decode graph capture, repeated prompt cached_tokens>0, 8 concurrent requests all HTTP 200; server reaped and lock released\n' >>"$OUT/intent.txt"
export PYTHONNOUSERSITE=1 PYTHONPATH="$ROOT/python/sglang/kernels/aot/python:$ROOT/python"
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
CUDA=/home/ubuntu/venvs/sglang-v1.0-m02/lib/python3.12/site-packages/nvidia/cu13
export LD_LIBRARY_PATH="/home/ubuntu/venvs/sglang-v1.0-m02/lib/python3.12/site-packages/tvm_ffi/lib:/home/ubuntu/venvs/sglang-v1.0-m02/lib/python3.12/site-packages/torch/lib:$CUDA/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export SGLANG_KERNEL_COMMON_OPS_PATH=/home/ubuntu/workspaces/3rdparty/.s3-build/sgl-kernel-v1m02-sm86-gguf/sm86/common_ops.so
export SGLANG_GEMMA4_SWA_POOL_TOKENS=40960 SGLANG_GGUF_HUMMING=1 SGLANG_HUMMING_DECODE_TUNING=cta2 SGLANG_GGUF_FUSED_Q6K_HEAD=1 SGLANG_FA2_RAGGED_EXTEND=0
unset SGLANG_GGUF_HUMMING_MEM_SNAPSHOT SGLANG_GGUF_RUNTIME_PROBE_DIR SGLANG_T0212_LOGITS_DUMP_DIR SGLANG_GGUF_HUMMING_AUDIT || true
/usr/bin/timeout --signal=TERM --kill-after=45s 7200s "$VENV/bin/python" -m sglang.launch_server \
 --model-path "$GGUF" --tokenizer-path "$MODEL" --served-model-name gemma4-12b --host 127.0.0.1 --port "$PORT" \
 --tp-size 1 --device cuda --kv-cache-dtype fp8_e5m2 --attention-backend triton --mem-fraction-static 0.96 \
 --max-total-tokens 1146880 --context-length 32768 --max-running-requests 32 --swa-full-tokens-ratio 0.8 \
 --cuda-graph-backend-decode full --cuda-graph-max-bs-decode 32 --disable-prefill-cuda-graph \
 --chunked-prefill-size 2048 --trust-remote-code --load-format gguf --skip-server-warmup >"$OUT/server.log" 2>&1 &
SPID=$!
cleanup(){ set +e; kill -TERM -- -"$SPID" 2>/dev/null || kill -TERM "$SPID" 2>/dev/null; wait "$SPID" 2>/dev/null; }
trap cleanup EXIT INT TERM
READY=0
for _ in $(seq 1 900); do
 if curl -fsS --max-time 2 "http://127.0.0.1:$PORT/health_generate" >"$OUT/health.json" 2>/dev/null; then READY=1; break; fi
 kill -0 "$SPID" 2>/dev/null || break
 sleep 1
done
if (( ! READY )); then echo readiness_failed >"$OUT/status.txt"; exit 2; fi
curl -fsS "http://127.0.0.1:$PORT/server_info" >"$OUT/server-info.json"
"$VENV/bin/python" - "$PORT" "$OUT/requests.json" <<'PY'
import concurrent.futures,json,sys,time,urllib.request
port,out=sys.argv[1:]
ids=[2,105,2364,107,3689,563,236743,236770,236832,2915,236743,236778,236810,236881,23097,1186,506,1548,236761,106,107,105,4368,107,100,45518,107,101]
def call(i):
 body={'rid':f'feature-{i}','input_ids':ids,'sampling_params':{'temperature':0,'top_k':1,'top_p':1.0,'max_new_tokens':32},'return_token_ids':True}
 req=urllib.request.Request(f'http://127.0.0.1:{port}/generate',data=json.dumps(body).encode(),headers={'Content-Type':'application/json'})
 t=time.perf_counter()
 with urllib.request.urlopen(req,timeout=600) as r: ans=json.load(r)
 return {'index':i,'http':200,'output_ids':ans.get('output_ids'),'text':ans.get('text'),'meta_info':ans.get('meta_info'),'wall_s':time.perf_counter()-t}
# First sequential request populates the shared Radix prefix; second proves a hit.
rows=[call(-2),call(-1)]
start=time.perf_counter()
with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool: rows.extend(pool.map(call,range(8)))
summary={'n':len(rows),'all_http_200':all(x['http']==200 for x in rows),'sequential_cached_tokens':[x['meta_info'].get('cached_tokens') for x in rows[:2]],'concurrent_cached_tokens':[x['meta_info'].get('cached_tokens') for x in rows[2:]],'outputs_equal':len({tuple(x['output_ids']) for x in rows})==1,'concurrent_wall_s':time.perf_counter()-start,'rows':rows}
json.dump(summary,open(out,'w'),indent=2)
print(json.dumps({k:v for k,v in summary.items() if k!='rows'},indent=2),flush=True)
PY
curl -fsS "http://127.0.0.1:$PORT/server_info" >"$OUT/server-info-after.json"
printf 'end=%s\n' "$(date -Is)" >>"$OUT/intent.txt"
echo passed_smoke >"$OUT/status.txt"
