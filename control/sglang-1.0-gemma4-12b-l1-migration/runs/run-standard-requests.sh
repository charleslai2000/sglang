#!/usr/bin/env bash
# Run the three pre-tokenized standard requests against eager BF16/Humming SGLang.
# Requires RUN_DIR containing prompts.json with the frozen prompt_ids, and a paired
# llama-results.json produced by the llama.cpp reference client.
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-1.0
VENV=/home/ubuntu/venvs/sglang-v1.0-m02
MODEL=/data/sglang-hicache/gemma4-12b/model
GGUF="$MODEL/gemma-4-12b-it-qat-q4_0.gguf"
LIB=/home/ubuntu/workspaces/3rdparty/.s3-build/sgl-kernel-v1m02-sm86-gguf/sm86/common_ops.so
RUN_DIR=${RUN_DIR:?set RUN_DIR to a durable run directory}
PORT=${PORT:-30382}
LOCK=/tmp/f1-r16b-gpu-exclusive.lock
exec 9>"$LOCK"; flock -n 9 || { echo "GPU lock busy: $LOCK" >&2; exit 75; }
cd "$ROOT"
export PYTHONPATH="$ROOT/python/sglang/kernels/aot/python:$ROOT/python${PYTHONPATH:+:$PYTHONPATH}"
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
export LD_LIBRARY_PATH="/home/ubuntu/venvs/sglang-v1.0-m02/lib/python3.12/site-packages/nvidia/cu13/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export SGLANG_KERNEL_COMMON_OPS_PATH="$LIB" SGLANG_GEMMA4_SWA_POOL_TOKENS=40960
export SGLANG_GGUF_HUMMING=1 SGLANG_FA2_RAGGED_EXTEND=0 SGLANG_GGUF_EXACT_LINEAR=0
unset SGLANG_GGUF_HUMMING_MEM SGLANG_GGUF_HUMMING_MEM_SNAPSHOT SGLANG_GGUF_RUNTIME_PROBE_DIR SGLANG_T0212_LOGITS_DUMP_DIR
printf 'start=%s\nhead=%s\nsha256=%s\nport=%s\n' "$(date -Is)" "$(git rev-parse HEAD)" "$(sha256sum "$GGUF" | cut -d' ' -f1)" "$PORT" >"$RUN_DIR/sglang-intent.txt"
setsid timeout --signal=TERM --kill-after=30s 2400s "$VENV/bin/python" -u -m sglang.launch_server \
  --model-path "$GGUF" --tokenizer-path "$MODEL" --served-model-name gemma4-12b \
  --host 127.0.0.1 --port "$PORT" --tp-size 1 --device cuda \
  --kv-cache-dtype bfloat16 --attention-backend triton --mem-fraction-static 0.96 \
  --max-total-tokens 65536 --context-length 32768 --max-running-requests 1 \
  --chunked-prefill-size 2048 --disable-prefill-cuda-graph --disable-decode-cuda-graph \
  --disable-radix-cache --trust-remote-code --load-format gguf --skip-server-warmup \
  >"$RUN_DIR/sglang.log" 2>&1 &
spid=$!
cleanup(){ kill -TERM -- -"$spid" 2>/dev/null || true; for i in $(seq 1 30); do kill -0 "$spid" 2>/dev/null || break; sleep 1; done; kill -KILL -- -"$spid" 2>/dev/null || true; wait "$spid" 2>/dev/null || true; }
trap cleanup EXIT INT TERM
ready=0
for i in $(seq 1 600); do curl -fsS "http://127.0.0.1:$PORT/health_generate" >"$RUN_DIR/sglang-health.json" 2>/dev/null && { ready=1; break; }; kill -0 "$spid" 2>/dev/null || break; sleep 1; done
if [[ "$ready" -ne 1 ]]; then echo readiness_failed; exit 1; fi
"$VENV/bin/python" - "$PORT" "$RUN_DIR/prompts.json" "$RUN_DIR/sglang-results.json" <<'PY'
import json,sys,time,urllib.request
port=int(sys.argv[1]); prompts=json.load(open(sys.argv[2])); results=[]
for p in prompts:
 body={'rid':p['id'],'input_ids':p['prompt_ids'],'sampling_params':{'temperature':0,'top_k':1,'top_p':1.0,'max_new_tokens':32},'return_token_ids':True}
 req=urllib.request.Request(f'http://127.0.0.1:{port}/generate',data=json.dumps(body).encode(),headers={'Content-Type':'application/json'})
 with urllib.request.urlopen(req,timeout=1800) as r: ans=json.load(r)
 p['sglang_text']=ans.get('text'); p['sglang_output_ids']=ans.get('output_ids'); p['sglang_meta_info']=ans.get('meta_info'); results.append(p)
 print(p['id'],ans.get('text'),flush=True)
json.dump(results,open(sys.argv[3],'w'),indent=2)
PY
