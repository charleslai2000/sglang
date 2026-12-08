#!/usr/bin/env bash
# Run the same frozen 32 T021.2 items on BF16 KV then FP8 E5M2 KV.
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-1.0
VENV=/home/ubuntu/venvs/sglang-v1.0-m02
MODEL=/data/sglang-hicache/gemma4-12b/official-w4a16-ct
LOCK=/tmp/f1-r16b-gpu-exclusive.lock
HERE="$ROOT/control/sglang-1.0-gemma4-12b-l1-migration/runs/w4a16-20261208"
FIX="$HERE/t0212-32-frozen.json"
OUT="$HERE/quality-32-$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$OUT"
sha256sum "$FIX" >"$OUT/fixture.sha256"
printf 'start=%s\n' "$(date -Is)" >"$OUT/intent.txt"
run_arm() {
 local arm=$1 dtype=$2 port=$3 armout
 armout="$OUT/$arm"
 mkdir -p "$armout"
 exec 9>"$LOCK"
 flock -n 9 || { echo "GPU_LOCK_BUSY arm=$arm" | tee -a "$OUT/intent.txt"; return 75; }
 printf 'arm=%s dtype=%s port=%s start=%s\n' "$arm" "$dtype" "$port" "$(date -Is)" >>"$OUT/intent.txt"
 CUDA="$VENV/lib/python3.12/site-packages/nvidia/cu13"; TVM="$VENV/lib/python3.12/site-packages/tvm_ffi/lib"; TORCH="$VENV/lib/python3.12/site-packages/torch/lib"
 export CXX=/usr/bin/c++ CUDA_HOME="$CUDA" CUDA_PATH="$CUDA" PYTHONPATH="$ROOT/python/sglang/kernels/aot/python:$ROOT/python" PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True LD_LIBRARY_PATH="$TVM:$TORCH:$CUDA/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}" SGLANG_KERNEL_COMMON_OPS_PATH=/home/ubuntu/workspaces/3rdparty/.s3-build/sgl-kernel-v1m02-sm86-gguf/sm86/common_ops.so
 timeout --signal=TERM --kill-after=30s 5400s "$VENV/bin/python" -m sglang.launch_server --model-path "$MODEL" --served-model-name gemma4-w4a16 --host 127.0.0.1 --port "$port" --tp-size 1 --device cuda --dtype bfloat16 --kv-cache-dtype "$dtype" --attention-backend triton --mem-fraction-static 0.90 --max-total-tokens 32768 --context-length 8192 --max-running-requests 8 --disable-prefill-cuda-graph --disable-decode-cuda-graph --disable-radix-cache --skip-server-warmup --trust-remote-code >"$armout/server.log" 2>&1 &
 local spid=$!
 cleanup(){ set +e; kill -TERM -- -"$spid" 2>/dev/null; wait "$spid" 2>/dev/null; }
 trap cleanup RETURN INT TERM
 local ready=0
 for _ in $(seq 1 1800); do curl -fsS "http://127.0.0.1:$port/health_generate" >/dev/null 2>&1 && { ready=1; break; }; kill -0 "$spid" 2>/dev/null || break; sleep 1; done
 if ((ready)); then
  curl -fsS "http://127.0.0.1:$port/server_info" >"$armout/server-info.json"
  "$VENV/bin/python" - "$port" "$FIX" "$armout" <<'PY'
import json,pathlib,sys,time,urllib.request
port,frozen,out=int(sys.argv[1]),pathlib.Path(sys.argv[2]),pathlib.Path(sys.argv[3]); cases=json.loads(frozen.read_text())['cases']; results=[]
for i,c in enumerate(cases,1):
 body={'rid':f"q{i:02d}",'input_ids':c['prompt_ids'],'sampling_params':{'max_new_tokens':1024,'temperature':0,'top_k':1,'top_p':1.0,'min_p':0.0,'stop':['Question:','<eos>']}}
 req=urllib.request.Request(f'http://127.0.0.1:{port}/generate',data=json.dumps(body).encode(),headers={'Content-Type':'application/json'}); start=time.perf_counter()
 with urllib.request.urlopen(req,timeout=300) as r: ans=json.load(r)
 results.append({'key':c['key'],'target':c['target'],'output_id':ans['output_ids'][0],'response':ans,'seconds':time.perf_counter()-start})
 if i%8==0: json.dump(results,open(out/'partial-results.json','w'),indent=2); print(f'{i}/{len(cases)} complete',flush=True)
json.dump(results,open(out/'results.json','w'),indent=2); print(f'completed {len(results)}',flush=True)
PY
  "$VENV/bin/python" - "$armout" <<'PY'
import pathlib,sys
p=pathlib.Path(sys.argv[1]); lines=[]
for line in (p/'server.log').read_text(errors='ignore').splitlines():
 if any(k in line.lower() for k in ('capture target decode cuda graph','full kv cache is allocated','swa kv cache is allocated','swakvpool mem usage','max_total_num_tokens=')): lines.append(line)
(p/'capacity-and-graph.log').write_text('\n'.join(lines)+'\n')
PY
 else printf 'readiness=FAIL\n' >>"$OUT/intent.txt"; fi
 cleanup; trap - RETURN INT TERM; exec 9>&-
 printf 'arm_end=%s ready=%s\n' "$(date -Is)" "$ready" >>"$OUT/intent.txt"
}
run_arm bf16 bfloat16 30448
run_arm fp8 fp8_e5m2 30449
"$VENV/bin/python" - "$OUT" <<'PY'
import json,pathlib,sys,re
out=pathlib.Path(sys.argv[1]); fixed=json.loads((out.parent/'t0212-32-frozen.json').read_text())['cases']; report={}; pat=re.compile(r'answer is \\(?([ABCDEFGHIJ])\\)?')
for arm in ('bf16','fp8'):
 data=json.load(open(out/arm/'results.json')); lookup={x['key']:x for x in data}; scored=[]
 for c in fixed:
  text=lookup[c['key']]['response']['text']; matches=pat.findall(text); pred=matches[0] if matches else None; scored.append({'key':c['key'],'target':c['target'],'prediction':pred,'correct':pred==c['target'],'completion_tokens':lookup[c['key']]['response']['meta_info']['completion_tokens'],'finish_reason':lookup[c['key']]['response']['meta_info']['finish_reason']})
 report[arm]={'n':len(data),'correct':sum(x['correct'] for x in scored),'accuracy':sum(x['correct'] for x in scored)/len(scored),'scored':scored}
report['comparison']={'bf16_minus_fp8_accuracy_pp':100*(report['bf16']['accuracy']-report['fp8']['accuracy']),'items_same_greedy_output':sum(a['response']['output_ids']==b['response']['output_ids'] for a,b in zip(json.load(open(out/'bf16/results.json')),json.load(open(out/'fp8/results.json'))))}
json.dump(report,open(out/'comparison.json','w'),indent=2); print(json.dumps({k:v for k,v in report.items() if k!='bf16' and k!='fp8'},indent=2))
PY
printf 'end=%s\n' "$(date -Is)" >>"$OUT/intent.txt"
printf '%s\n' "$OUT"
