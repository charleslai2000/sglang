#!/usr/bin/env bash
# Final production-config T021.2 32-item quality regression, one bounded service.
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-1.0; VENV=/home/ubuntu/venvs/sglang-v1.0-m02
MODEL=/data/sglang-hicache/gemma4-12b/model; GGUF=$MODEL/gemma-4-12b-it-qat-q4_0.gguf
FIX=$ROOT/control/sglang-1.0-gemma4-12b-l1-migration/runs/w4a16-20261208/t0212-32-frozen.json
LOCK=/tmp/f1-r16b-gpu-exclusive.lock; PORT=${PORT:-30595}
OUT=${OUT:-$ROOT/control/sglang-1.0-gemma4-12b-l1-migration/runs/final-gguf-quality-$(date -u +%Y%m%dT%H%M%SZ)}
mkdir -p "$OUT"; sha256sum "$FIX" >"$OUT/fixture.sha256"
exec 9>"$LOCK"; flock -n 9 || { echo GPU_LOCK_BUSY; exit 75; }
ss -ltnp | grep -q ":$PORT\\b" && { echo PORT_BUSY; exit 91; } || true
printf 'start=%s\nhead=%s\nmodel=%s\nfixture=%s\nport=%s\nkv=fp8_e5m2\nhumming=1\nq6k_fused=1\ncta2=1\nradix=1\ngraph=full\nchunk=2048\nmax_new_tokens=1024\nstop=Question:,<eos>\n' "$(date -Is)" "$(git -C "$ROOT" rev-parse HEAD)" "$GGUF" "$FIX" "$PORT" >"$OUT/intent.txt"
export PYTHONNOUSERSITE=1 PYTHONPATH="$ROOT/python/sglang/kernels/aot/python:$ROOT/python"
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
CUDA=/home/ubuntu/venvs/sglang-v1.0-m02/lib/python3.12/site-packages/nvidia/cu13
export LD_LIBRARY_PATH="/home/ubuntu/venvs/sglang-v1.0-m02/lib/python3.12/site-packages/tvm_ffi/lib:/home/ubuntu/venvs/sglang-v1.0-m02/lib/python3.12/site-packages/torch/lib:$CUDA/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export SGLANG_KERNEL_COMMON_OPS_PATH=/home/ubuntu/workspaces/3rdparty/.s3-build/sgl-kernel-v1m02-sm86-gguf/sm86/common_ops.so
export SGLANG_GEMMA4_SWA_POOL_TOKENS=40960 SGLANG_GGUF_HUMMING=1 SGLANG_HUMMING_DECODE_TUNING=cta2 SGLANG_GGUF_FUSED_Q6K_HEAD=1 SGLANG_FA2_RAGGED_EXTEND=0
unset SGLANG_GGUF_HUMMING_MEM_SNAPSHOT SGLANG_GGUF_RUNTIME_PROBE_DIR SGLANG_T0212_LOGITS_DUMP_DIR SGLANG_GGUF_HUMMING_AUDIT || true
/usr/bin/timeout --signal=TERM --kill-after=45s 7200s "$VENV/bin/python" -m sglang.launch_server --model-path "$GGUF" --tokenizer-path "$MODEL" --served-model-name gemma4-12b --host 127.0.0.1 --port "$PORT" --tp-size 1 --device cuda --kv-cache-dtype fp8_e5m2 --attention-backend triton --mem-fraction-static .96 --max-total-tokens 1146880 --context-length 32768 --max-running-requests 8 --swa-full-tokens-ratio .8 --cuda-graph-backend-decode full --cuda-graph-max-bs-decode 32 --disable-prefill-cuda-graph --chunked-prefill-size 2048 --trust-remote-code --load-format gguf --skip-server-warmup >"$OUT/server.log" 2>&1 &
SPID=$!; echo "wrapper_pid=$SPID" >>"$OUT/intent.txt"
cleanup(){ local rc=$?; set +e; kill -TERM -- -"$SPID" 2>/dev/null || kill -TERM "$SPID" 2>/dev/null; wait "$SPID" 2>/dev/null; echo "end=$(date -Is) exit=$rc gpu=$(nvidia-smi --query-gpu=memory.used,utilization.gpu --format=csv,noheader | tr '\n' ';')" >>"$OUT/intent.txt"; }
trap cleanup EXIT INT TERM
ready=0; for _ in $(seq 1 900); do curl -fsS --max-time 2 "http://127.0.0.1:$PORT/health_generate" >"$OUT/health.json" 2>/dev/null && { ready=1; break; }; kill -0 "$SPID" 2>/dev/null || break; sleep 1; done
(( ready )) || { echo readiness_failed >"$OUT/status.txt"; exit 1; }
curl -fsS "http://127.0.0.1:$PORT/server_info" >"$OUT/server-info.json"
"$VENV/bin/python" - "$PORT" "$FIX" "$OUT" <<'PY'
import json,re,sys,urllib.request
port,fix,out=sys.argv[1:]; items=json.load(open(fix))['cases']; results=[]
for i,item in enumerate(items):
 body={'input_ids':item['prompt_ids'],'sampling_params':{'temperature':0,'top_k':1,'top_p':1.0,'min_p':0.0,'stop':['Question:','<eos>'],'max_new_tokens':1024},'return_token_ids':True}
 req=urllib.request.Request(f'http://127.0.0.1:{port}/generate',data=json.dumps(body).encode(),headers={'Content-Type':'application/json'})
 with urllib.request.urlopen(req,timeout=1800) as r: ans=json.load(r)
 results.append({'index':i,'key':item['key'],'target':item['target'],'input_ids':item['prompt_ids'],'output_ids':ans.get('output_ids'),'text':ans.get('text'),'meta_info':ans.get('meta_info')})
 print(f"completed {i+1}/{len(items)} {item['key']}",flush=True)
json.dump({'count':len(results),'results':results},open(out+'/results.json','w'),indent=2)
pat=re.compile(r'answer is \(([A-J])\)'); scored=[]
for x in results:
 m=pat.findall(x['text'] or ''); pred=m[-1] if m else None; finish=x['meta_info'].get('finish_reason')
 scored.append({'key':x['key'],'target':x['target'],'prediction':pred,'correct':pred==x['target'],'completion_tokens':len(x['output_ids'] or []),'finish_reason':finish})
json.dump({'n':len(scored),'correct':sum(x['correct'] for x in scored),'accuracy':sum(x['correct'] for x in scored)/len(scored),'scored':scored},open(out+'/comparison.json','w'),indent=2)
print(f"score={sum(x['correct'] for x in scored)}/{len(scored)}",flush=True)
PY
echo completed >"$OUT/status.txt"
