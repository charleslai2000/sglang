#!/usr/bin/env bash
# Paired llama.cpp /completion and SGLang /generate on identical tokenized prompts.
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-1.0
VENV=/home/ubuntu/venvs/sglang-v1.0-m02
MODEL=/data/sglang-hicache/gemma4-12b/model
GGUF=$MODEL/gemma-4-12b-it-qat-q4_0.gguf
LLAMA=/home/ubuntu/workspaces/3rdparty/llama.cpp-t021/build/bin/llama-server
LIB=/home/ubuntu/workspaces/3rdparty/.s3-build/sgl-kernel-v1m02-sm86-gguf/sm86/common_ops.so
OUT=${OUT:-$ROOT/control/sglang-1.0-gemma4-12b-l1-migration/runs/instruction-ab-$(date -u +%Y%m%dT%H%M%SZ)}
LLAMA_PORT=${LLAMA_PORT:-30381}; SGLANG_PORT=${SGLANG_PORT:-30382}; LOCK=/tmp/f1-r16b-gpu-exclusive.lock
mkdir -p "$OUT"
exec 9>"$LOCK"; flock -n 9 || { echo "GPU lock busy: $LOCK" >&2; exit 75; }
cd "$ROOT"
printf 'start=%s\nhead=%s\ngguf_sha256=%s\nllama=%s\nout=%s\n' "$(date -Is)" "$(git rev-parse HEAD)" "$(sha256sum "$GGUF"|cut -d' ' -f1)" "$LLAMA" "$OUT" >"$OUT/intent.txt"
# Use the checkpoint's canonical chat template with enable_thinking=False; save the exact IDs sent to both APIs.
"$VENV/bin/python" - "$MODEL" "$OUT/prompts.json" <<'PY'
import json,sys
from transformers import AutoTokenizer
t=AutoTokenizer.from_pretrained(sys.argv[1],trust_remote_code=True)
texts=[
 'What is 17 plus 25? Give only the number.',
 'Name the capital of France and give one reason it is well known.',
 'In one sentence, explain why plants need sunlight.'
]
out=[]
for i,text in enumerate(texts,1):
 e=t.apply_chat_template([{'role':'user','content':text}],tokenize=True,add_generation_prompt=True,enable_thinking=False)
 ids=e['input_ids']
 assert ids[-4:]==[100,45518,107,101], ids[-8:]
 out.append({'id':f'prompt-{i}','user_text':text,'thinking':False,'prompt_ids':ids,'prompt_tokens':len(ids)})
json.dump(out,open(sys.argv[2],'w'),indent=2);print(json.dumps([{'id':x['id'],'tokens':x['prompt_tokens'],'ids':x['prompt_ids']} for x in out]),flush=True)
PY
# llama.cpp GGUF/Q4_0 reference; disable cache reuse between fixed prompts.
setsid "$LLAMA" --model "$GGUF" --host 127.0.0.1 --port "$LLAMA_PORT" --ctx-size 8192 --n-gpu-layers 99 --parallel 1 --no-webui --jinja --flash-attn off --no-cache-prompt >"$OUT/llama.log" 2>&1 &
lpid=$!
cleanup(){ set +e; if [[ -n "${spid:-}" ]]; then kill -TERM -- -"$spid" 2>/dev/null; wait "$spid" 2>/dev/null; fi; if [[ -n "${lpid:-}" ]]; then kill -TERM -- -"$lpid" 2>/dev/null; wait "$lpid" 2>/dev/null; fi; }
spid=; trap cleanup EXIT INT TERM
ready=0
for i in $(seq 1 300); do curl -fsS "http://127.0.0.1:$LLAMA_PORT/health" >/dev/null 2>&1 && { ready=1; break; }; kill -0 "$lpid" 2>/dev/null || break; sleep 1; done
if (( ! ready )); then echo "llama-server failed readiness" >&2; exit 1; fi
# llama.cpp completion accepts token-ID arrays. Record generated IDs for exact
# greedy comparison; the prompt contains no shared completion-cache state.
"$VENV/bin/python" - "$LLAMA_PORT" "$OUT/prompts.json" "$OUT/llama-results.json" <<'PY'
import json,sys,urllib.request
port=int(sys.argv[1]); prompts=json.load(open(sys.argv[2])); results=[]
for p in prompts:
 body={'prompt':p['prompt_ids'],'n_predict':32,'temperature':0.0,'top_k':1,'n_probs':0,'return_tokens':True,'cache_prompt':False,'ignore_eos':False}
 req=urllib.request.Request(f'http://127.0.0.1:{port}/completion',data=json.dumps(body).encode(),headers={'Content-Type':'application/json'})
 with urllib.request.urlopen(req,timeout=2400) as r: ans=json.load(r)
 row={'id':p['id'],'prompt_ids':p['prompt_ids'],'user_text':p['user_text'],'text':ans.get('content'),'output_ids':ans.get('tokens'),'tokens_predicted':ans.get('tokens_predicted'),'tokens_evaluated':ans.get('tokens_evaluated'),'stop_type':ans.get('stop_type')}
 results.append(row); print(row['id'],row['output_ids'],flush=True)
json.dump(results,open(sys.argv[3],'w'),indent=2)
PY
kill -TERM -- -"$lpid" 2>/dev/null || true; wait "$lpid" 2>/dev/null || true; lpid=
export PYTHONPATH="$ROOT/python/sglang/kernels/aot/python:$ROOT/python"
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
export LD_LIBRARY_PATH="/home/ubuntu/venvs/sglang-v1.0-m02/lib/python3.12/site-packages/nvidia/cu13/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export SGLANG_KERNEL_COMMON_OPS_PATH="$LIB" SGLANG_GEMMA4_SWA_POOL_TOKENS=40960 SGLANG_GGUF_HUMMING=1 SGLANG_FA2_RAGGED_EXTEND=0
export SGLANG_GGUF_EXACT_LINEAR=0
# This run intentionally uses the frozen eager BF16 validation configuration.
setsid timeout --signal=TERM --kill-after=30s 2400s "$VENV/bin/python" -m sglang.launch_server \
 --model-path "$GGUF" --tokenizer-path "$MODEL" --served-model-name gemma4-12b --host 127.0.0.1 --port "$SGLANG_PORT" \
 --tp-size 1 --device cuda --kv-cache-dtype bfloat16 --attention-backend triton --mem-fraction-static 0.96 \
 --max-total-tokens 65536 --context-length 32768 --max-running-requests 1 --swa-full-tokens-ratio 0.8 \
 --chunked-prefill-size 2048 --disable-prefill-cuda-graph --disable-decode-cuda-graph --disable-radix-cache \
 --trust-remote-code --load-format gguf --skip-server-warmup >"$OUT/sglang.log" 2>&1 &
spid=$!
ready=0
for i in $(seq 1 600); do curl -fsS "http://127.0.0.1:$SGLANG_PORT/health_generate" >/dev/null 2>&1 && { ready=1; break; }; kill -0 "$spid" 2>/dev/null || break; sleep 1; done
if (( ! ready )); then echo "sglang failed readiness" >&2; exit 1; fi
"$VENV/bin/python" - "$SGLANG_PORT" "$OUT/prompts.json" "$OUT/llama-results.json" "$OUT/paired-results.json" <<'PY'
import json,sys,urllib.request
port=int(sys.argv[1]); prompts=json.load(open(sys.argv[2])); llama=json.load(open(sys.argv[3])); out=[]
for i,p in enumerate(prompts):
 body={'rid':p['id'],'input_ids':p['prompt_ids'],'sampling_params':{'max_new_tokens':32,'temperature':0,'top_k':1,'top_p':1.0,'min_p':0.0},'return_token_ids':True}
 req=urllib.request.Request(f'http://127.0.0.1:{port}/generate',data=json.dumps(body).encode(),headers={'Content-Type':'application/json'})
 with urllib.request.urlopen(req,timeout=900) as r: ans=json.load(r)
 row={'id':p['id'],'prompt_ids':p['prompt_ids'],'llama_output_ids':llama[i].get('output_ids'),'sglang_output_ids':ans.get('output_ids'),'llama_text':llama[i].get('text'),'sglang_text':ans.get('text'),'sglang_meta_info':ans.get('meta_info')}
 out.append(row); print(row['id'],'ids_equal=',row['llama_output_ids']==row['sglang_output_ids'],flush=True)
json.dump(out,open(sys.argv[4],'w'),indent=2)
PY
printf 'end=%s\n' "$(date -Is)" >>"$OUT/intent.txt"
cleanup; trap - EXIT INT TERM
printf '%s\n' "$OUT"
