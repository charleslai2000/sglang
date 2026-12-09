#!/usr/bin/env bash
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-1.0
HERE="$ROOT/control/sglang-1.0-gemma4-12b-l1-migration/runs"
VENV=/home/ubuntu/venvs/sglang-v1.0-m02
MODEL=/data/sglang-hicache/gemma4-12b/model
GGUF="$MODEL/gemma-4-12b-it-qat-q4_0.gguf"
LOCK=/tmp/f1-r16b-gpu-exclusive.lock
PORT=${PORT:-30503}
OUT=${OUT:-"$HERE/gguf-standard-$(date -u +%Y%m%dT%H%M%SZ)"}
FIX="$ROOT/control/sglang-1.0-gemma4-12b-l1-migration/runs/w4a16-20261208/baseline-20261208T180000Z/prompts.json"
mkdir -p "$OUT"
exec 9>"$LOCK"; flock -n 9 || { echo "GPU lock busy: $LOCK" >&2; exit 75; }
printf 'start=%s\nout=%s\nport=%s\nlock=%s\n' "$(date -Is)" "$OUT" "$PORT" "$LOCK" >"$OUT/intent.txt"
printf 'model=%s\n' "$GGUF" >>"$OUT/intent.txt"
printf 'kernel_binary=%s\n' /home/ubuntu/workspaces/3rdparty/.s3-build/sgl-kernel-v1m02-sm86-gguf/sm86/common_ops.so >>"$OUT/intent.txt"
cd "$ROOT"
export PYTHONPATH="$ROOT/python/sglang/kernels/aot/python:$ROOT/python${PYTHONPATH:+:$PYTHONPATH}"
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
export LD_LIBRARY_PATH="/home/ubuntu/venvs/sglang-v1.0-m02/lib/python3.12/site-packages/nvidia/cu13/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export SGLANG_KERNEL_COMMON_OPS_PATH=/home/ubuntu/workspaces/3rdparty/.s3-build/sgl-kernel-v1m02-sm86-gguf/sm86/common_ops.so
export SGLANG_GEMMA4_SWA_POOL_TOKENS=40960 SGLANG_GGUF_HUMMING=1 SGLANG_FA2_RAGGED_EXTEND=0
export SGLANG_GGUF_HUMMING_MEM="$OUT/module-storage.jsonl"
export SGLANG_GGUF_HUMMING_MEM_SNAPSHOT=1
export SGLANG_GGUF_RUNTIME_PROBE_DIR="$OUT/runtime-tensors"
export SGLANG_T0212_LOGITS_DUMP_DIR="$OUT/logits"
mkdir -p "$SGLANG_GGUF_RUNTIME_PROBE_DIR" "$SGLANG_T0212_LOGITS_DUMP_DIR"
timeout --signal=TERM --kill-after=30s 1800s "$VENV/bin/python" -m sglang.launch_server \
  --model-path "$GGUF" --tokenizer-path "$MODEL" --served-model-name gemma4-12b \
  --host 127.0.0.1 --port "$PORT" --tp-size 1 --device cuda \
  --kv-cache-dtype bfloat16 --attention-backend triton --mem-fraction-static 0.96 \
  --max-total-tokens 1146880 --context-length 32768 --max-running-requests 32 \
  --chunked-prefill-size 2048 --disable-prefill-cuda-graph --disable-decode-cuda-graph \
  --disable-radix-cache --trust-remote-code --load-format gguf --skip-server-warmup \
  >"$OUT/server.log" 2>&1 &
server_pid=$!
printf 'server_pid=%s\n' "$server_pid" >>"$OUT/intent.txt"
cleanup(){ kill -TERM -- -"$server_pid" 2>/dev/null || kill -TERM "$server_pid" 2>/dev/null || true; wait "$server_pid" 2>/dev/null || true; }
trap cleanup EXIT INT TERM
ready=0
for i in $(seq 1 600); do
  if curl -fsS "http://127.0.0.1:$PORT/health_generate" >"$OUT/health.json" 2>/dev/null; then ready=1; break; fi
  kill -0 "$server_pid" 2>/dev/null || break
  sleep 1
done
if (( ! ready )); then echo readiness_failed; exit 1; fi
"$VENV/bin/python" - "$FIX" "$PORT" "$OUT/results.json" <<'PY'
import json,sys,time,requests
fixture=json.load(open(sys.argv[1])); port=sys.argv[2]; out=[]
for p in fixture:
 payload={'input_ids':p['prompt_ids'],'sampling_params':{'temperature':0,'top_k':1,'max_new_tokens':32},'return_logprob':True,'logprob_start_len':0}
 r=requests.post(f'http://127.0.0.1:{port}/generate',json=payload,timeout=600); r.raise_for_status(); d=r.json()
 out.append({'id':p['id'],'prompt_ids':p['prompt_ids'],'user_text':p['user_text'],'response':d})
 print(p['id'],d.get('text'),flush=True)
json.dump(out,open(sys.argv[3],'w'),indent=2)
PY
printf 'end=%s\n' "$(date -Is)" >>"$OUT/intent.txt"
