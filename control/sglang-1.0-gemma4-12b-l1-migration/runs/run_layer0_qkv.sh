#!/usr/bin/env bash
# One bounded Layer-0 internal capture; preserves frozen cache settings and uses eager execution.
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-1.0
VENV=/home/ubuntu/venvs/sglang-v1.0-m02
GGUF=/data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf
LIB=/home/ubuntu/workspaces/3rdparty/.s3-build/sgl-kernel-v1m02-sm86-gguf/sm86/common_ops.so
LOCK=/tmp/f1-r16b-gpu-exclusive.lock
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
OUT=${OUT:-/data/sglang-hicache/gemma4-12b/runs/layer0-qkv-$STAMP}
PORT=${PORT:-30229}
RID="m02-layer0-$STAMP"
mkdir -p "$OUT/tensors" "$OUT/logs"
exec 9>"$LOCK"; flock -n 9 || { echo "GPU lock busy: $LOCK" >&2; exit 75; }
cd "$ROOT"
export PYTHONPATH="$ROOT/python/sglang/kernels/aot/python:$ROOT/python:$ROOT/control/sglang-1.0-gemma4-12b-l1-migration/runs"
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
export LD_LIBRARY_PATH="/home/ubuntu/venvs/sglang-v1.0-m02/lib/python3.12/site-packages/nvidia/cu13/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export SGLANG_KERNEL_COMMON_OPS_PATH="$LIB" SGLANG_GEMMA4_SWA_POOL_TOKENS=40960
export SGLANG_GGUF_HUMMING=0 SGLANG_FA2_RAGGED_EXTEND=0
export SGLANG_GGUF_RUNTIME_PROBE_DIR="$OUT/tensors"
export SGLANG_GGUF_RUNTIME_PROBE_RIDS="$RID"
cat > "$OUT/hook-spec.json" <<EOF
[{"name":"layer0-qkv","target_modules":["model.layers.0.self_attn.qkv_proj"],"hook_factory":"sglang.srt.layers.quantization.layer0_hook_runtime:layer0_hook_factory","config":{"output_dir":"$OUT/tensors","allowed_rids":["$RID"]}}]
EOF
printf 'start=%s\nhost=%s\npid=wrapper-self\nport=%s\nrid=%s\nout=%s\nlock=%s\nmodel_sha256=%s\nlibrary_sha256=%s\ncommand=TP1 eager, no radix, one request; 1800s timeout\nhook_spec=%s\n' "$(date -Is)" "$(hostname)" "$PORT" "$RID" "$OUT" "$LOCK" "$(sha256sum "$GGUF"|cut -d' ' -f1)" "$(sha256sum "$LIB"|cut -d' ' -f1)" "$OUT/hook-spec.json" > "$OUT/intent.txt"
"$VENV/bin/python" - "$OUT" "$RID" <<'PY'
import json, pathlib, sys
out=pathlib.Path(sys.argv[1]); rid=sys.argv[2]
(out/'tensors'/'active-request.json').write_text(json.dumps({'rid':rid})+'\n')
PY
set +e
timeout --signal=TERM --kill-after=30s 1800s "$VENV/bin/python" -m sglang.launch_server \
 --model-path "$GGUF" --tokenizer-path /data/sglang-hicache/gemma4-12b/model --served-model-name gemma4-12b \
 --host 127.0.0.1 --port "$PORT" --tp-size 1 --device cuda --kv-cache-dtype fp8_e5m2 \
 --attention-backend triton --mem-fraction-static .96 --max-total-tokens 1146880 --context-length 32768 \
 --max-running-requests 1 --swa-full-tokens-ratio .8 --chunked-prefill-size 2048 \
 --disable-decode-cuda-graph --disable-prefill-cuda-graph --disable-radix-cache \
 --forward-hooks "$(cat "$OUT/hook-spec.json")" \
 --trust-remote-code --load-format gguf --skip-server-warmup >"$OUT/logs/server.log" 2>&1 &
pid=$!
set -e
echo "server_pid=$pid" >> "$OUT/intent.txt"
cleanup(){ kill -TERM -- -"$pid" 2>/dev/null || kill -TERM "$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true; }
trap cleanup EXIT INT TERM
ready=0
for _ in $(seq 1 600); do
 if curl -fsS "http://127.0.0.1:$PORT/health_generate" >"$OUT/health.json" 2>/dev/null; then ready=1; break; fi
 kill -0 "$pid" 2>/dev/null || break
 sleep 1
done
(( ready )) || { echo 'server failed readiness' >&2; exit 124; }
"$VENV/bin/python" - "$PORT" "$RID" "$OUT" <<'PY'
import json, pathlib, sys, urllib.request
port, rid, out = int(sys.argv[1]), sys.argv[2], pathlib.Path(sys.argv[3])
# One exact input token keeps forward-hook and in-model captures unambiguous.
ids=[202022]
(out/'request-input.json').write_text(json.dumps({'rid':rid,'input_ids':ids})+'\n')
body={'rid':rid,'input_ids':ids,'sampling_params':{'max_new_tokens':1,'temperature':0},'return_token_ids':True}
req=urllib.request.Request(f'http://127.0.0.1:{port}/generate',data=json.dumps(body).encode(),headers={'Content-Type':'application/json'})
with urllib.request.urlopen(req,timeout=600) as response: result=json.load(response)
(out/'completion.json').write_text(json.dumps(result,indent=2)+'\n')
print('tokens',len(ids),'output',result.get('output_ids'),flush=True)
PY
rc=$?
echo "client_rc=$rc end=$(date -Is)" >> "$OUT/intent.txt"
exit "$rc"
