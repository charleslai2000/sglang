#!/usr/bin/env bash
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-1.0; VENV=/home/ubuntu/venvs/sglang-v1.0-m02; MODEL=/data/sglang-hicache/gemma4-12b/official-w4a16-ct; FEATURE=$1; PORT=$2; LOCK=/tmp/f1-r16b-gpu-exclusive.lock; OUT="$ROOT/control/sglang-1.0-gemma4-12b-l1-migration/runs/w4a16-20261208/$FEATURE-requests-$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$OUT"; exec 9>"$LOCK"; flock -n 9 || exit 75
printf 'start=%s\nfeature=%s\n' "$(date -Is)" "$FEATURE" >"$OUT/intent.txt"
CUDA="$VENV/lib/python3.12/site-packages/nvidia/cu13"; TVM="$VENV/lib/python3.12/site-packages/tvm_ffi/lib"; TORCH="$VENV/lib/python3.12/site-packages/torch/lib"; export CXX=/usr/bin/c++ CUDA_HOME="$CUDA" CUDA_PATH="$CUDA" PYTHONPATH="$ROOT/python/sglang/kernels/aot/python:$ROOT/python" PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True LD_LIBRARY_PATH="$TVM:$TORCH:$CUDA/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}" SGLANG_KERNEL_COMMON_OPS_PATH=/home/ubuntu/workspaces/3rdparty/.s3-build/sgl-kernel-v1m02-sm86-gguf/sm86/common_ops.so
ARGS=(--model-path "$MODEL" --served-model-name gemma4-w4a16 --host 127.0.0.1 --port "$PORT" --tp-size 1 --device cuda --dtype bfloat16 --attention-backend triton --mem-fraction-static 0.90 --max-total-tokens 4096 --context-length 2048 --max-running-requests 1 --skip-server-warmup --trust-remote-code --kv-cache-dtype bfloat16)
case "$FEATURE" in cudagraph) ARGS+=(--disable-radix-cache --cuda-graph-max-bs-decode 1);; radix) ARGS+=(--disable-decode-cuda-graph);; esac
printf 'command=' >>"$OUT/intent.txt"; printf '%q ' "$VENV/bin/python" -m sglang.launch_server "${ARGS[@]}" >>"$OUT/intent.txt"; printf '\n' >>"$OUT/intent.txt"
timeout --signal=TERM --kill-after=30s 3600s "$VENV/bin/python" -m sglang.launch_server "${ARGS[@]}" >"$OUT/server.log" 2>&1 & spid=$!
cleanup(){ set +e; kill -TERM -- -"$spid" 2>/dev/null; wait "$spid" 2>/dev/null; }; trap cleanup EXIT INT TERM
ready=0; for i in $(seq 1 1200); do curl -fsS "http://127.0.0.1:$PORT/health_generate" >/dev/null 2>&1 && { ready=1; break; }; kill -0 "$spid" 2>/dev/null || break; sleep 1; done
if ((ready)); then "$VENV/bin/python" - "$PORT" "$MODEL" "$OUT" <<'PY'
import json,pathlib,sys,time,urllib.request
port,model,out=int(sys.argv[1]),sys.argv[2],pathlib.Path(sys.argv[3]); from transformers import AutoTokenizer
tok=AutoTokenizer.from_pretrained(model,trust_remote_code=True); texts=['What is 17 plus 25? Give only the number.','Name the capital of France and give one reason it is well known.','In one sentence, explain why plants need sunlight.']; results=[]
for i,text in enumerate(texts,1):
 ids=tok.apply_chat_template([{'role':'user','content':text}],tokenize=True,add_generation_prompt=True,enable_thinking=False)['input_ids']; body={'rid':f'prompt-{i}','input_ids':ids,'sampling_params':{'max_new_tokens':32,'temperature':0,'top_k':1,'top_p':1.0,'min_p':0.0}}; req=urllib.request.Request(f'http://127.0.0.1:{port}/generate',data=json.dumps(body).encode(),headers={'Content-Type':'application/json'}); start=time.perf_counter()
 with urllib.request.urlopen(req,timeout=300) as r: ans=json.load(r)
 results.append({'id':f'prompt-{i}','prompt_tokens':len(ids),'response':ans,'seconds':time.perf_counter()-start})
json.dump(results,open(out/'results.json','w'),indent=2); print(json.dumps(results,default=str),flush=True)
PY
 curl -fsS "http://127.0.0.1:$PORT/server_info" >"$OUT/server-info.json" || true
 grep -Ei "cuda.?graph|capture" "$OUT/server.log" >"$OUT/graph-evidence.log" || true
fi
if ((ready)); then curl -fsS "http://127.0.0.1:$PORT/server_info" >"$OUT/server-info.json" || true; grep -Ei "cuda.?graph|capture" "$OUT/server.log" >"$OUT/graph-evidence.log" || true; fi
printf 'ready=%s\nend=%s\n' "$ready" "$(date -Is)" >>"$OUT/intent.txt"; cleanup; trap - EXIT INT TERM; printf '%s\n' "$OUT"
