#!/usr/bin/env bash
# Run the frozen 32 T021.2 prompts on the active official GGUF route, BF16 KV.
# This is targeted regression coverage, not a broad model quality benchmark.
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-1.0
VENV=/home/ubuntu/venvs/sglang-v1.0-m02
MODEL=/data/sglang-hicache/gemma4-12b/model
GGUF=$MODEL/gemma-4-12b-it-qat-q4_0.gguf
HERE="$ROOT/control/sglang-1.0-gemma4-12b-l1-migration/runs/w4a16-20261208"
FIX="$HERE/t0212-32-frozen.json"
LOCK=/tmp/f1-r16b-gpu-exclusive.lock
OUT="${OUT:-$ROOT/control/sglang-1.0-gemma4-12b-l1-migration/runs/gguf-quality-$(date -u +%Y%m%dT%H%M%SZ)}"
PORT=${PORT:-30584}
mkdir -p "$OUT"
sha256sum "$FIX" >"$OUT/fixture.sha256"
printf 'start=%s\nhead=%s\nfixture=%s\nmodel=%s\nkv=bf16\nmem_fraction_static=0.96\nmax_total_tokens=65536\n' "$(date -Is)" "$(git -C "$ROOT" rev-parse HEAD)" "$FIX" "$GGUF" >"$OUT/intent.txt"
exec 9>"$LOCK"; flock -n 9 || { echo GPU_LOCK_BUSY; exit 75; }
if ss -ltnp | grep -q ":$PORT\\b"; then echo "PORT_BUSY $PORT"; exit 91; fi
export PYTHONNOUSERSITE=1 PYTHONPATH="$ROOT/python/sglang/kernels/aot/python:$ROOT/python"
CUDA=/home/ubuntu/venvs/sglang-v1.0-m02/lib/python3.12/site-packages/nvidia/cu13
export LD_LIBRARY_PATH="/home/ubuntu/venvs/sglang-v1.0-m02/lib/python3.12/site-packages/tvm_ffi/lib:/home/ubuntu/venvs/sglang-v1.0-m02/lib/python3.12/site-packages/torch/lib:$CUDA/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export SGLANG_KERNEL_COMMON_OPS_PATH=/home/ubuntu/workspaces/3rdparty/.s3-build/sgl-kernel-v1m02-sm86-gguf/sm86/common_ops.so
export SGLANG_GEMMA4_SWA_POOL_TOKENS=40960 SGLANG_GGUF_HUMMING=1 SGLANG_HUMMING_DECODE_TUNING=cta2 SGLANG_GGUF_FUSED_Q6K_HEAD=1
unset SGLANG_GGUF_HUMMING_MEM_SNAPSHOT SGLANG_GGUF_RUNTIME_PROBE_DIR SGLANG_T0212_LOGITS_DUMP_DIR SGLANG_GGUF_HUMMING_AUDIT || true
/usr/bin/timeout --signal=TERM --kill-after=30s 7200s "$VENV/bin/python" -m sglang.launch_server \
 --model-path "$GGUF" --tokenizer-path "$MODEL" --served-model-name gemma4-12b --host 127.0.0.1 --port "$PORT" \
 --tp-size 1 --device cuda --kv-cache-dtype bf16 --attention-backend triton --mem-fraction-static 0.96 \
 --max-total-tokens 65536 --context-length 8192 --max-running-requests 8 --swa-full-tokens-ratio 0.8 \
 --cuda-graph-backend-decode disabled --disable-prefill-cuda-graph --chunked-prefill-size 2048 \
 --trust-remote-code --load-format gguf --skip-server-warmup >"$OUT/server.log" 2>&1 &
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
"$VENV/bin/python" - "$PORT" "$FIX" "$OUT/results.json" <<'PY'
import json,sys,urllib.request
port,fixture_path,out_path=sys.argv[1:]
fixture=json.load(open(fixture_path))
items=fixture.get('cases',fixture.get('items',fixture)) if isinstance(fixture,dict) else fixture
results=[]
for i,item in enumerate(items):
 ids=item.get('prompt_ids',item.get('input_ids',item.get('prompt_token_ids')))
 if ids is None: raise ValueError(f'fixture item {i} has no input ids')
 body={'input_ids':ids,'sampling_params':{'temperature':0,'top_k':1,'top_p':1.0,'min_p':0.0,'stop':['Question:','<eos>'],'max_new_tokens':1024},'return_token_ids':True}
 req=urllib.request.Request(f'http://127.0.0.1:{port}/generate',data=json.dumps(body).encode(),headers={'Content-Type':'application/json'})
 with urllib.request.urlopen(req,timeout=600) as r: ans=json.load(r)
 results.append({'index':i,'input_ids':ids,'output_ids':ans.get('output_ids'),'text':ans.get('text'),'meta_info':ans.get('meta_info')})
 print(f'completed {i+1}/{len(items)}',flush=True)
json.dump({'count':len(results),'results':results},open(out_path,'w'),indent=2)
fixed=items
import re
pat=re.compile(r'answer is \(([A-J])\)')
scored=[]
for item,result in zip(fixed,results):
 matches=pat.findall(result['text'] or '')
 prediction=matches[-1] if matches else None
 scored.append({'key':item.get('key',str(result['index'])),'target':item.get('target'),'prediction':prediction,'correct':prediction==item.get('target'),'completion_tokens':result['meta_info']['completion_tokens'],'finish_reason':result['meta_info']['finish_reason']})
json.dump({'n':len(scored),'correct':sum(x['correct'] for x in scored),'accuracy':sum(x['correct'] for x in scored)/len(scored),'scored':scored},open(out_path.replace('results.json','comparison.json'),'w'),indent=2)
print(f"score={sum(x['correct'] for x in scored)}/{len(scored)}",flush=True)
PY
printf 'end=%s\n' "$(date -Is)" >>"$OUT/intent.txt"
echo completed >"$OUT/status.txt"
