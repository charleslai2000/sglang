#!/usr/bin/env bash
# Bounded T021.2 exact-token-history replay on v1, preserving frozen resources.
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-1.0
VENV=/home/ubuntu/venvs/sglang-v1.0-m02
GGUF=/data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf
LIB=/home/ubuntu/workspaces/3rdparty/.s3-build/sgl-kernel-v1m02-sm86-gguf/sm86/common_ops.so
FIX=/data/sglang-hicache/gemma4-12b/runs/t0212/aligned-histories
OUT="${OUT:-$ROOT/control/sglang-1.0-gemma4-12b-l1-migration/runs/t0212-v1-$(date -u +%Y%m%dT%H%M%SZ)}"
PORT=${PORT:-30227}; LOCK=/tmp/f1-r16b-gpu-exclusive.lock
mkdir -p "$OUT/runtime-tensors" "$OUT/logits"
exec 9>"$LOCK"; flock -n 9 || { echo "GPU lock busy" >&2; exit 75; }
cd "$ROOT"
export PYTHONPATH="$ROOT/python/sglang/kernels/aot/python:$ROOT/python"
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
export LD_LIBRARY_PATH="/home/ubuntu/venvs/sglang-v1.0-m02/lib/python3.12/site-packages/nvidia/cu13/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export SGLANG_KERNEL_COMMON_OPS_PATH="$LIB" SGLANG_GEMMA4_SWA_POOL_TOKENS=40960
export SGLANG_GGUF_HUMMING=0 SGLANG_FA2_RAGGED_EXTEND=0
export SGLANG_GGUF_RUNTIME_PROBE_DIR="$OUT/runtime-tensors"
export SGLANG_GGUF_EXACT_LINEAR="${SGLANG_GGUF_EXACT_LINEAR:-0}"
export SGLANG_GGUF_EXACT_LINEAR_CHUNK="${SGLANG_GGUF_EXACT_LINEAR_CHUNK:-2048}"
RUN_INDICES=${RUN_INDICES:-0,2,14}
printf 'start=%s\nhost=%s\nport=%s\nlock=%s\nlibrary=%s\nlibrary_sha256=%s\nmodel_sha256=%s\nfixture=%s\ncommand=python -m sglang.launch_server --load-format gguf --kv-cache-dtype fp8_e5m2 --disable-decode-cuda-graph --disable-prefill-cuda-graph --disable-radix-cache\nexact_linear=%s\nindices=%s\ncompletion=requested aligned histories replayed and server reaped\n' "$(date -Is)" "$(hostname)" "$PORT" "$LOCK" "$LIB" "$(sha256sum "$LIB"|cut -d' ' -f1)" "$(sha256sum "$GGUF"|cut -d' ' -f1)" "$FIX" "$SGLANG_GGUF_EXACT_LINEAR" "$RUN_INDICES" > "$OUT/intent.txt"
timeout --signal=TERM --kill-after=30s 3600s "$VENV/bin/python" -m sglang.launch_server \
 --model-path "$GGUF" --tokenizer-path /data/sglang-hicache/gemma4-12b/model --served-model-name gemma4-12b \
 --host 127.0.0.1 --port "$PORT" --tp-size 1 --device cuda --kv-cache-dtype fp8_e5m2 \
 --attention-backend triton --mem-fraction-static .96 --max-total-tokens 1146880 --context-length 32768 \
 --max-running-requests 1 --swa-full-tokens-ratio .8 --chunked-prefill-size 2048 \
 --disable-decode-cuda-graph --disable-prefill-cuda-graph --disable-radix-cache --trust-remote-code --load-format gguf --skip-server-warmup \
 >"$OUT/server.log" 2>&1 &
pid=$!
cleanup(){ kill -TERM -- -"$pid" 2>/dev/null || kill -TERM "$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true; }
trap cleanup EXIT INT TERM
ready=0
for i in $(seq 1 600); do
 if curl -fsS "http://127.0.0.1:$PORT/health_generate" >"$OUT/health.json" 2>/dev/null; then ready=1; break; fi
 kill -0 "$pid" 2>/dev/null || break; sleep 1
done
(( ready )) || { echo 'server not ready' >&2; exit 124; }
RUN_INDICES="$RUN_INDICES" "$VENV/bin/python" - "$PORT" "$FIX" "$OUT" <<'PY'
import json, pathlib, sys, urllib.request
port, fixture, out = int(sys.argv[1]), pathlib.Path(sys.argv[2]), pathlib.Path(sys.argv[3])
for idx in map(int, __import__('os').environ.get('RUN_INDICES', '0,2,14').split(',')):
    item=json.loads((fixture/f'history-{idx}.json').read_text())
    rid=f"m02-t0212-{idx}"
    ids=item['token_ids']
    import os
    os.environ['SGLANG_GGUF_RUNTIME_PROBE_RIDS']=rid
    body={'rid':rid,'input_ids':ids,'sampling_params':{'max_new_tokens':1,'temperature':0},'return_logprob':False,'return_token_ids':True}
    req=urllib.request.Request(f'http://127.0.0.1:{port}/generate',data=json.dumps(body).encode(),headers={'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=600) as res: result=json.load(res)
    result['fixture']={**{k:item[k] for k in ('subject','doc_id','question_id','prompt_sha256','prefix_len')},'rid':rid}
    (out/f'history-{idx}-completion.json').write_text(json.dumps(result,indent=2)+'\n')
    print(idx,len(ids),result.get('output_ids'),flush=True)
PY
printf 'client_rc=0\nend=%s\n' "$(date -Is)" >> "$OUT/intent.txt"
echo "$OUT"
