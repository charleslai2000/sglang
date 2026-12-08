#!/usr/bin/env bash
# One bounded controlled Gemma4 logits run. Invoke separately for A/B/C.
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-1.0
VENV=/home/ubuntu/venvs/sglang-v1.0-m02
MODEL=/data/sglang-hicache/gemma4-12b/model
GGUF=$MODEL/gemma-4-12b-it-qat-q4_0.gguf
LIB=/home/ubuntu/workspaces/3rdparty/.s3-build/sgl-kernel-v1m02-sm86-gguf/sm86/common_ops.so
LOCK=/tmp/f1-r16b-gpu-exclusive.lock
MODE=${MODE:-A}; KV=${KV:-fp8_e5m2}; PORT=${PORT:-30231}
OUT=${OUT:-$ROOT/control/sglang-1.0-gemma4-12b-l1-migration/runs/controlled-$MODE-$(date -u +%Y%m%dT%H%M%SZ)}
RID=controlled-${MODE}-fixedprompt
mkdir -p "$OUT/tensors"
exec 9>"$LOCK"; flock -n 9 || { echo "GPU lock busy: $LOCK" >&2; exit 75; }
cd "$ROOT"
export PYTHONPATH="$ROOT/python/sglang/kernels/aot/python:$ROOT/python"
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
export LD_LIBRARY_PATH="/home/ubuntu/venvs/sglang-v1.0-m02/lib/python3.12/site-packages/nvidia/cu13/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export SGLANG_KERNEL_COMMON_OPS_PATH="$LIB" SGLANG_GEMMA4_SWA_POOL_TOKENS=40960
export SGLANG_GGUF_HUMMING=0 SGLANG_FA2_RAGGED_EXTEND=0
export SGLANG_GGUF_RUNTIME_PROBE_DIR="$OUT/tensors" SGLANG_GGUF_RUNTIME_PROBE_RIDS="$RID"
export SGLANG_GGUF_EXACT_LINEAR=0
if [[ "$MODE" == B || "$MODE" == C ]]; then export SGLANG_GGUF_EXACT_LINEAR=1; fi
printf 'start=%s\nmode=%s\nkv=%s\nrid=%s\nport=%s\nlock=%s\nhead=%s\ngguf_sha256=%s\nlibrary_sha256=%s\nexact_linear=%s\ncommand=TP1 triton, graphs off, radix off, fixed input_ids [818,5279,529,7001,563], max_new_tokens=1\ncompletion=full logits captured, generation recorded, server reaped\n' "$(date -Is)" "$MODE" "$KV" "$RID" "$PORT" "$LOCK" "$(git rev-parse HEAD)" "$(sha256sum "$GGUF"|cut -d' ' -f1)" "$(sha256sum "$LIB"|cut -d' ' -f1)" "$SGLANG_GGUF_EXACT_LINEAR" > "$OUT/intent.txt"
timeout --signal=TERM --kill-after=30s 2400s "$VENV/bin/python" -m sglang.launch_server \
 --model-path "$GGUF" --tokenizer-path "$MODEL" --served-model-name gemma4-12b \
 --host 127.0.0.1 --port "$PORT" --tp-size 1 --device cuda --kv-cache-dtype "$KV" \
 --attention-backend triton --mem-fraction-static .96 --max-total-tokens 1146880 --context-length 32768 \
 --max-running-requests 1 --swa-full-tokens-ratio .8 --chunked-prefill-size 2048 \
 --disable-decode-cuda-graph --disable-prefill-cuda-graph --disable-radix-cache \
 --trust-remote-code --load-format gguf --skip-server-warmup >"$OUT/server.log" 2>&1 &
pid=$!
cleanup(){ kill -TERM -- -"$pid" 2>/dev/null || kill -TERM "$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true; }
trap cleanup EXIT INT TERM
ready=0
for i in $(seq 1 600); do
 if curl -fsS "http://127.0.0.1:$PORT/health_generate" >"$OUT/health.json" 2>/dev/null; then ready=1; break; fi
 if grep -q 'The server is fired up and ready to roll!' "$OUT/server.log" && curl --max-time 2 -fsS "http://127.0.0.1:$PORT/health" >/dev/null 2>&1; then
   ready=1
   printf 'readiness_fallback=server-ready-log plus /health endpoint\n' >> "$OUT/intent.txt"
   break
 fi
 kill -0 "$pid" 2>/dev/null || break; sleep 1
done
((ready)) || { echo 'server not ready within bounded readiness window' >&2; exit 124; }
"$VENV/bin/python" - "$PORT" "$OUT" "$RID" <<'PY'
import json, pathlib, sys, urllib.request
port,out,rid=int(sys.argv[1]),pathlib.Path(sys.argv[2]),sys.argv[3]
body={'rid':rid,'input_ids':[818,5279,529,7001,563], 'sampling_params':{'max_new_tokens':1,'temperature':0},'return_token_ids':True}
req=urllib.request.Request(f'http://127.0.0.1:{port}/generate',data=json.dumps(body).encode(),headers={'Content-Type':'application/json'})
with urllib.request.urlopen(req,timeout=900) as r: result=json.load(r)
(out/'completion.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps({'output_ids':result.get('output_ids'),'prompt_tokens':result.get('meta_info',{}).get('prompt_tokens')}),flush=True)
PY
printf 'end=%s\n' "$(date -Is)" >> "$OUT/intent.txt"
echo "$OUT"
