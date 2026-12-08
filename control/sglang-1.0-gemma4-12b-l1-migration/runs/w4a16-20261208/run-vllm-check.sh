#!/usr/bin/env bash
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-1.0
VENV=/home/ubuntu/venvs/vllm-gemma4
MODEL=/data/sglang-hicache/gemma4-12b/official-w4a16-ct
OUT="$ROOT/control/sglang-1.0-gemma4-12b-l1-migration/runs/w4a16-20261208/vllm-$(date -u +%Y%m%dT%H%M%SZ)"
PORT=${PORT:-30431}; LOCK=/tmp/f1-r16b-gpu-exclusive.lock
mkdir -p "$OUT"; exec 9>"$LOCK"; flock -n 9 || { echo 'GPU lock busy' >&2; exit 75; }
printf 'start=%s\nhead=%s\nmodel=%s\ncommand=vllm api_server --model %s --dtype bfloat16 --quantization compressed-tensors --enforce-eager --disable-prefix-caching --max-model-len 2048 --gpu-memory-utilization 0.88\n' "$(date -Is)" "$(git -C "$ROOT" rev-parse HEAD)" "$MODEL" "$MODEL" > "$OUT/intent.txt"
timeout --signal=TERM --kill-after=30s 1800s "$VENV/bin/python" -m vllm.entrypoints.openai.api_server --model "$MODEL" --served-model-name gemma4-w4a16 --host 127.0.0.1 --port "$PORT" --dtype bfloat16 --quantization compressed-tensors --enforce-eager --disable-prefix-caching --max-model-len 2048 --gpu-memory-utilization 0.88 --max-num-seqs 1 --trust-remote-code --max-num-batched-tokens 2496 >"$OUT/server.log" 2>&1 & spid=$!
cleanup(){ set +e; kill -TERM -- -"$spid" 2>/dev/null; wait "$spid" 2>/dev/null; }
trap cleanup EXIT INT TERM
ready=0
for i in $(seq 1 900); do curl -fsS "http://127.0.0.1:$PORT/health" >/dev/null 2>&1 && { ready=1; break; }; kill -0 "$spid" 2>/dev/null || break; sleep 1; done
if ((ready)); then
 "$VENV/bin/python" - "$PORT" "$MODEL" "$OUT" <<'PY'
import json,pathlib,sys,time,urllib.request
port,model,out=int(sys.argv[1]),sys.argv[2],pathlib.Path(sys.argv[3]); base=pathlib.Path('/home/ubuntu/workspaces/3rdparty/sglang-1.0/control/sglang-1.0-gemma4-12b-l1-migration/runs/w4a16-20261208/baseline-20261208T180000Z'); ps=json.load(open(base/'prompts.json')); results=[]
for p in ps:
 body={'model':'gemma4-w4a16','prompt':p['prompt_ids'],'max_tokens':32,'temperature':0,'top_p':1,'logprobs':5}; req=urllib.request.Request(f'http://127.0.0.1:{port}/v1/completions',data=json.dumps(body).encode(),headers={'Content-Type':'application/json'}); t=time.perf_counter()
 try:
  with urllib.request.urlopen(req,timeout=600) as r: ans=json.load(r)
  results.append({'id':p['id'],'response':ans,'seconds':time.perf_counter()-t})
 except Exception as e: results.append({'id':p['id'],'error':repr(e)});break
json.dump(results,open(out/'results.json','w'),indent=2);print(json.dumps(results,default=str),flush=True)
PY
fi
printf 'ready=%s\nend=%s\n' "$ready" "$(date -Is)" >>"$OUT/intent.txt"
cleanup; trap - EXIT INT TERM
printf '%s\n' "$OUT"
