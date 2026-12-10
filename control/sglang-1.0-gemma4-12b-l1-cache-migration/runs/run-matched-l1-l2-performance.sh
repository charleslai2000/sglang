#!/usr/bin/env bash
# Matched official one_batch_server L1 versus native L1+L2 performance pair.
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-1.0
VENV=/home/ubuntu/venvs/sglang-v1.0-m02
MODEL=/data/sglang-hicache/gemma4-12b/model
GGUF=$MODEL/gemma-4-12b-it-qat-q4_0.gguf
AOT=$ROOT/python/sglang/kernels/aot/python
LOCK=/tmp/f1-r16b-gpu-exclusive.lock
OUT=${OUT:-$ROOT/control/sglang-1.0-gemma4-12b-l1-cache-migration/runs/l1-l2-performance/paired-official-$(date -u +%Y%m%dT%H%M%SZ)}
PORT_BASE=${PORT_BASE:-31650}
PROMPTS=32
INPUT_TOKENS=1024
OUTPUT_TOKENS=128
ACTIVE_SPID= ACTIVE_PORT= ACTIVE_DIR= LOCK_HELD=0
if [[ -e $OUT ]]; then echo "OUTPUT_EXISTS $OUT" >&2; exit 94; fi
mkdir -p "$OUT"

export PYTHONNOUSERSITE=1 PYTHONPATH="$AOT:$ROOT/python"
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
CUDA=$VENV/lib/python3.12/site-packages/nvidia/cu13
export LD_LIBRARY_PATH="$VENV/lib/python3.12/site-packages/tvm_ffi/lib:$VENV/lib/python3.12/site-packages/torch/lib:$CUDA/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export SGLANG_CACHE_DIR=/data/sglang-hicache/gemma4-12b/cache HF_HOME=/data/sglang-hicache/gemma4-12b/cache/hf-home
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_DATASETS_OFFLINE=1
export SGLANG_GGUF_HUMMING=1 SGLANG_GGUF_FUSED_Q6K_HEAD=1 SGLANG_HUMMING_DECODE_TUNING=cta2
export SGLANG_GEMMA4_SWA_POOL_TOKENS=40960 SGLANG_FA2_RAGGED_EXTEND=0
export SGLANG_KERNEL_COMMON_OPS_PATH=/home/ubuntu/workspaces/3rdparty/.s3-build/sgl-kernel-v1m02-sm86-gguf/sm86/common_ops.so

cat >"$OUT/official-client.py" <<'PY'
import hashlib
import json
import struct
import sys

import sglang.benchmark.one_batch_server as benchmark

fixture_path = sys.argv[1]
sys.argv = [sys.argv[0], *sys.argv[2:]]
original_get_dataset = benchmark.get_dataset


def capture_official_dataset(args, tokenizer, model_id=None):
    rows = original_get_dataset(args, tokenizer, model_id=model_id)
    if args.dataset_name == "random":
        if not args.dataset_path or not __import__('os').path.isfile(args.dataset_path):
            raise RuntimeError(f"official ShareGPT dataset missing: {args.dataset_path!r}")
        prompts = [row.prompt for row in rows]
        if len(prompts) != 32 or any(not isinstance(prompt, list) for prompt in prompts):
            raise RuntimeError("official random dataset did not return 32 token-ID prompts")
        if any(len(prompt) != 1024 for prompt in prompts):
            raise RuntimeError("official random dataset prompt length differs from 1024")
        if len({tuple(prompt) for prompt in prompts}) != len(prompts):
            raise RuntimeError("official seeded random dataset produced duplicate prompts")
        payload = b"".join(struct.pack(f"<{len(prompt)}q", *prompt) for prompt in prompts)
        with open(fixture_path, "wb") as stream:
            stream.write(payload)
        with open(fixture_path + ".json", "w") as stream:
            json.dump(
                {
                    "dataset": args.dataset_name,
                    "seed": args.seed,
                    "batch_size": len(prompts),
                    "input_tokens_each": 1024,
                    "dtype": "little-endian int64",
                    "sha256": hashlib.sha256(payload).hexdigest(),
                    "prompt_sha256": [
                        hashlib.sha256(struct.pack(f"<{len(p)}q", *p)).hexdigest()
                        for p in prompts
                    ],
                },
                stream,
                indent=2,
            )
    return rows


benchmark.get_dataset = capture_official_dataset
benchmark.cli_main()
PY

cat >"$OUT/intent.txt" <<EOF
purpose=matched frozen M02 compute L1 versus L1+L2 using official one_batch_server workload
start=$(date -Is)
head=$(git -C "$ROOT" rev-parse HEAD)
model=$GGUF tokenizer=$MODEL
workload=batch=32 parallel random distinct prompts seed=42 input=$INPUT_TOKENS output=$OUTPUT_TOKENS
compute=official Q4_0 GGUF + Humming + eligible fused Q6_K head/fallback + FP8 E5M2 + CTA2 + decode full graph bs32 + SWA 40960 + chunk 2048 + mem_fraction .96 + requested max_total_tokens 1146880 (realized Full=1123829)
arms=serial L1(no HiCache), L1+L2(native RustUnifiedTreeCore, write_through, kernel/page_first, host cache, default ratio=2 with host-memory auto-sizing), no L3
l2_duplicate_reclaim=disabled for isolation, SGLANG_HICACHE_SKIP_HOST_DUPLICATE_RECLAIM=1
server_timeout_s=10800 client_timeout_s=1800 outer_timeout_s=14400 cleanup=terminate/reap own process group, verify port/GPU/lock
realized_device_capacity_required=Full=1123829 SWA=40960 from M02 accepted server_info, not requested max_total_tokens
acceptance=official client exit 0, one result for all 32 successful prompts, matched actual output-token and early-stop counts across arms (EOS stops allowed and recorded; max requested 4096), identical captured input-ID fixture, matched actual device capacities, L3 disabled, source/binary identity recorded, all resources cleaned
EOF

stop_service() {
  local spid=$1 port=$2 dir=$3 port_rc
  set +e
  kill -TERM -- -"$spid" 2>/dev/null
  for _ in $(seq 1 30); do kill -0 "$spid" 2>/dev/null || break; sleep 1; done
  kill -KILL -- -"$spid" 2>/dev/null
  wait "$spid" 2>/dev/null
  for _ in $(seq 1 30); do
    if ! ss -ltn | grep -q ":$port\\b"; then break; fi
    sleep 1
  done
  ss -ltnp | grep ":$port\\b" >"$dir/port-after.txt" 2>&1
  port_rc=$?
  nvidia-smi --query-gpu=timestamp,memory.used,utilization.gpu --format=csv >"$dir/gpu-after.csv" 2>&1
  awk '/MemTotal:|MemAvailable:|Shmem:|Mlocked:/{print}' /proc/meminfo >"$dir/host-memory-after.txt"
  if (( port_rc == 0 )); then echo PORT_STILL_LISTENING >"$dir/cleanup-status.txt"; else echo port_closed >"$dir/cleanup-status.txt"; fi
  ps -eo pid,ppid,pgid,stat,etime,cmd | grep -F -- "--port $port" | grep -v grep >"$dir/processes-after.txt" 2>&1
  if (( port_rc == 0 )); then echo "cleanup failed: listener remains on port $port" >&2; return 1; fi
  if [[ -s "$dir/processes-after.txt" ]]; then echo "cleanup failed: process remains for port $port" >&2; return 1; fi
  if [[ -n $ACTIVE_SPID && $ACTIVE_SPID == "$spid" ]]; then ACTIVE_SPID= ACTIVE_PORT= ACTIVE_DIR=; fi
  return 0
}

cleanup_active() {
  local rc=$? cleanup_rc=0
  trap - EXIT INT TERM
  set +e
  if [[ -n ${WATCHDOG_PID:-} ]]; then kill -TERM -- -"$WATCHDOG_PID" 2>/dev/null; wait "$WATCHDOG_PID" 2>/dev/null; fi
  if [[ -n $ACTIVE_SPID ]]; then stop_service "$ACTIVE_SPID" "$ACTIVE_PORT" "$ACTIVE_DIR" || cleanup_rc=$?; fi
  if (( LOCK_HELD )); then flock -u 9 2>/dev/null; exec 9>&-; LOCK_HELD=0; fi
  if (( rc == 0 && cleanup_rc != 0 )); then rc=$cleanup_rc; fi
  exit "$rc"
}
trap cleanup_active EXIT
trap 'exit 143' TERM
trap 'exit 130' INT

# A detached watchdog enforces the complete pair's wall-clock bound.
MAIN_PID=$$
setsid bash -c 'sleep 14400; kill -TERM "$1"' _ "$MAIN_PID" >/dev/null 2>&1 &
WATCHDOG_PID=$!

run_arm() {
  local arm=$1 port=$2 hicache=$3 dir="$OUT/$1" used
  mkdir -p "$dir"
  exec 9>"$LOCK"
  if (( ! LOCK_HELD )); then
    flock -n 9 || { echo GPU_LOCK_BUSY >"$dir/status.txt"; return 90; }
    LOCK_HELD=1
  fi
  if ss -ltn | grep -q ":$port\\b"; then echo "PORT_BUSY $port" >"$dir/status.txt"; return 91; fi
  used=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | head -1 | tr -d ' ')
  if [[ ! "$used" =~ ^[0-9]+$ ]] || (( used > 128 )); then echo "GPU_NOT_IDLE memory_mib=$used" >"$dir/status.txt"; return 92; fi
  ps -eo cmd= | grep -E 'sglang.launch_server|benchmark.one_batch_server|l2_probe.py' | grep -v grep >"$dir/preexisting-workloads.txt" || true
  if [[ -s "$dir/preexisting-workloads.txt" ]]; then echo ACTIVE_WORKLOAD_FOUND >"$dir/status.txt"; return 93; fi

  export SGLANG_UNIFIED_RADIX_TREE_CORE_BACKEND=rust
  export SGLANG_HICACHE_SKIP_HOST_DUPLICATE_RECLAIM=1
  if [[ "$hicache" == 1 ]]; then export SGLANG_RUST_BUILD_MODE=force; else unset SGLANG_RUST_BUILD_MODE || true; fi
  local args=(--model-path "$GGUF" --tokenizer-path "$MODEL" --served-model-name gemma4-12b --host 127.0.0.1 --port "$port" --tp-size 1 --device cuda --kv-cache-dtype fp8_e5m2 --attention-backend triton --mem-fraction-static .96 --max-total-tokens 1146880 --context-length 32768 --max-running-requests 32 --swa-full-tokens-ratio .8 --cuda-graph-backend-decode full --cuda-graph-max-bs-decode 32 --disable-prefill-cuda-graph --chunked-prefill-size 2048 --trust-remote-code --load-format gguf --skip-server-warmup --enable-metrics --log-level info)
  if [[ "$hicache" == 1 ]]; then args+=(--enable-hierarchical-cache --hicache-write-policy write_through --hicache-io-backend kernel --hicache-mem-layout page_first --hicache-host-memory-mode cache); fi
  printf '%q ' "$VENV/bin/python" -m sglang.launch_server "${args[@]}" >"$dir/launch-argv.txt"; echo >>"$dir/launch-argv.txt"
  {
    printf 'arm=%s port=%s hicache=%s start=%s\n' "$arm" "$port" "$hicache" "$(date -Is)"
    printf 'head=%s\n' "$(git -C "$ROOT" rev-parse HEAD)"
    printf 'hicache_ratio_argument=omitted; default ratio and host-memory auto-sizing apply\n'
    printf 'dataset=/data/sglang-hicache/datasets/ShareGPT_V3_unfiltered_cleaned_split.json\n'
    printf 'expected_device_capacity=Full:1123829 SWA:40960 (M02 accepted server_info)\n'
  } >"$dir/manifest.txt"
  nvidia-smi --query-gpu=timestamp,memory.used,utilization.gpu --format=csv >"$dir/gpu-before.csv"
  awk '/MemTotal:|MemAvailable:|Shmem:|Mlocked:/{print}' /proc/meminfo >"$dir/host-memory-before.txt"

  setsid /usr/bin/timeout --signal=TERM --kill-after=45s 10800s "$VENV/bin/python" -m sglang.launch_server "${args[@]}" >"$dir/server.log" 2>&1 &
  ACTIVE_SPID=$!; ACTIVE_PORT=$port; ACTIVE_DIR=$dir
  echo "server_process_group=$ACTIVE_SPID" >>"$dir/manifest.txt"
  local ready=0
  for _ in $(seq 1 1200); do
    if curl -fsS --max-time 2 "http://127.0.0.1:$port/health_generate" >"$dir/health.json" 2>/dev/null; then ready=1; break; fi
    kill -0 "$ACTIVE_SPID" 2>/dev/null || break
    sleep 1
  done
  if (( ! ready )); then echo SERVER_READY_FAILED >"$dir/status.txt"; tail -80 "$dir/server.log" >"$dir/server-tail-on-failure.txt"; return 2; fi
  curl -fsS --max-time 30 "http://127.0.0.1:$port/server_info" >"$dir/server-info.json"
  curl -fsS --max-time 30 "http://127.0.0.1:$port/metrics" >"$dir/metrics-before.prom" || true
  "$VENV/bin/python" - "$dir/server-info.json" "$dir/server-capacity.json" "$hicache" <<'PY'
import json,sys
info=json.load(open(sys.argv[1])); state=info.get('internal_states',[{}])[0]; mem=state.get('memory_usage',{})
ratio=state.get('hicache_ratio')
if not isinstance(ratio,(int,float)) or ratio<=0: raise SystemExit(f'invalid resolved HiCache ratio in server_info: {ratio!r}')
out={'enable_hierarchical_cache':state.get('enable_hierarchical_cache'),'hicache_write_policy':state.get('hicache_write_policy'),'hicache_io_backend':state.get('hicache_io_backend'),'hicache_mem_layout':state.get('hicache_mem_layout'),'hicache_host_memory_mode':state.get('hicache_host_memory_mode'),'hicache_storage_backend':state.get('hicache_storage_backend'),'hicache_ratio':ratio,'hicache_resolved_effective_ratio':ratio,'hicache_requested_default_ratio':2.0 if sys.argv[3]=='1' else None,'hicache_host_memory_fraction':state.get('hicache_host_memory_fraction'),'max_total_tokens':state.get('max_total_tokens'),'token_capacity':mem.get('token_capacity'),'token_capacity_swa':mem.get('token_capacity_swa'),'token_capacity_window':mem.get('token_capacity_window'),'max_running_requests':state.get('max_running_requests'),'chunked_prefill_size':state.get('chunked_prefill_size'),'kv_cache_dtype':state.get('kv_cache_dtype'),'cuda_graph_backend_decode':state.get('cuda_graph_backend_decode'),'cuda_graph_max_bs_decode':state.get('cuda_graph_max_bs_decode'),'context_length':state.get('context_length'),'mem_fraction_static':state.get('mem_fraction_static'),'swa_full_tokens_ratio':state.get('swa_full_tokens_ratio'),'hicache_expected':sys.argv[3]=='1'}
json.dump(out,open(sys.argv[2],'w'),indent=2)
if (sys.argv[3]=='1') != bool(state.get('enable_hierarchical_cache')): raise SystemExit('HiCache arm does not match server_info')
if state.get('radix_cache_backend') not in (None,'radix'):
 raise SystemExit(f"unexpected radix cache backend: {state.get('radix_cache_backend')!r}")
if out['token_capacity'] is None or out['token_capacity_swa'] is None:
 raise SystemExit('actual Full/SWA device capacities are required for both arms')
if out['token_capacity']!=1123829 or out['token_capacity_swa']!=40960:
 raise SystemExit(f"realized Full/SWA device capacities differ from frozen M02: {out['token_capacity']}/{out['token_capacity_swa']}")
if state.get('hicache_storage_backend') is not None: raise SystemExit('L3 backend unexpectedly enabled')
for k,v in {'max_running_requests':32,'chunked_prefill_size':2048,'kv_cache_dtype':'fp8_e5m2','cuda_graph_backend_decode':'full','context_length':32768}.items():
 if state.get(k)!=v: raise SystemExit(f'{k} mismatch: {state.get(k)!r} != {v!r}')
if sys.argv[3]=='1':
 for k,v in {'hicache_write_policy':'write_through','hicache_io_backend':'kernel','hicache_mem_layout':'page_first','hicache_host_memory_mode':'cache'}.items():
  if state.get(k)!=v: raise SystemExit(f'{k} mismatch: {state.get(k)!r} != {v!r}')
 if state.get('hicache_ratio') is None: raise SystemExit('effective L2 ratio missing from server_info')
if state.get('max_total_tokens')!=1146880: raise SystemExit(f"requested max_total_tokens mismatch: {state.get('max_total_tokens')!r}")
if state.get('mem_fraction_static')!=0.96: raise SystemExit(f"mem_fraction_static mismatch: {state.get('mem_fraction_static')!r}")
if state.get('swa_full_tokens_ratio')!=0.8: raise SystemExit(f"SWA ratio mismatch: {state.get('swa_full_tokens_ratio')!r}")
PY
  if [[ "$hicache" == 1 ]]; then
    "$VENV/bin/python" - "$ROOT" "$dir/rust-extension-identity.json" <<'PY'
import hashlib,json,pathlib,sys
root=pathlib.Path(sys.argv[1])
from sglang.srt.mem_cache.rust_tree_core.extension import bindings
path=pathlib.Path(bindings.__file__).resolve()
from sglang.srt.rust_extensions.loader import _discover_crate,_source_digest
crate=_discover_crate(root/'rust','sglang.srt.mem_cache.rust_tree_core.mem_cache')
identity={'module_file':str(path),'binary_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'source_fingerprint':_source_digest(crate.workspace,crate.source_inputs),'torch_version':__import__('torch').__version__}
json.dump(identity,open(sys.argv[2],'w'),indent=2)
PY
  fi
  if [[ "$hicache" == 1 ]]; then
    grep -E 'Allocating full hierarchical KV host pool:|Allocating swa hierarchical KV host pool:' "$dir/server.log" >"$dir/host-pool-lines.txt" || true
    grep -q 'Allocating full hierarchical KV host pool:' "$dir/host-pool-lines.txt"
    grep -q 'Allocating swa hierarchical KV host pool:' "$dir/host-pool-lines.txt"
    "$VENV/bin/python" - "$dir/host-pool-lines.txt" "$dir/server-capacity.json" "$dir/server.log" <<'PY'
import json,re,sys
text=open(sys.argv[1]).read(); path=sys.argv[2]; d=json.load(open(path)); log=open(sys.argv[3],errors='ignore').read()
for name in ('full','swa'):
 m=re.search(rf'Allocating {name} hierarchical KV host pool: (\d+) tokens, ([0-9.]+) GB host memory\.',text)
 if not m: raise SystemExit(f'{name} Host pool capacity line missing')
 d[f'host_capacity_{name}']=int(m.group(1)); d[f'host_memory_{name}_gb']=float(m.group(2))
for name,device_key in (('full','token_capacity'),('swa','token_capacity_swa')):
 device=int(d[device_key]); host=int(d[f'host_capacity_{name}'])
 if device<=0 or host<=0: raise SystemExit(f'invalid {name} device/host token capacity')
 d[f'allocated_ratio_{name}']=host/device
requested=2.0  # _handle_hicache_ratio_default resolves an omitted ratio to 2.0 in cache mode.
effective=min(d['allocated_ratio_full'],d['allocated_ratio_swa'])
if effective<=0 or effective>requested+0.01:
 raise SystemExit(f'invalid HiCache auto-sizing ratio: requested={requested} effective={effective}')
if abs(d['allocated_ratio_full']-d['allocated_ratio_swa'])>0.01:
 raise SystemExit(f'Full/SWA allocated ratios differ: {d["allocated_ratio_full"]} vs {d["allocated_ratio_swa"]}')
if abs(float(d['hicache_ratio'])-effective)>0.01:
 raise SystemExit(f"server_info resolved ratio {d['hicache_ratio']} differs from allocated Host/Device ratio {effective}")
d['effective_ratio_from_allocated_pools']=effective
d['hicache_auto_sizing']={'requested_ratio':requested,'effective_ratio_from_allocated_pools':effective,'evidence':'omitted CLI ratio defaults to 2.0; auto-sizing overrides runtime HiCache ratio before server_info and host-pool allocation'}
match=re.search(r'HiCache auto-sizing: ratio ([0-9.]+) -> ([0-9.]+); ([0-9.]+) GiB host memory per rank',log)
if match:
 log_requested,log_effective,budget=map(float,match.groups())
 if abs(log_requested-requested)>0.01 or abs(log_effective-effective)>0.01: raise SystemExit('auto-sizing log differs from allocated capacity ratios')
 d['hicache_auto_sizing'].update({'logged_requested_ratio':log_requested,'logged_effective_ratio':log_effective,'host_budget_gib_per_rank':budget})
json.dump(d,open(path,'w'),indent=2)
PY
  fi
  awk '/MemTotal:|MemAvailable:|Shmem:|Mlocked:/{print}' /proc/meminfo >"$dir/host-memory-after-pool.txt"

  local client_rc=0 fixture="$dir/official-input-ids.i64le" fixture_manifest="$dir/official-input-ids.i64le.json" client="$OUT/official-client.py" result="$dir/one-batch.jsonl"
  (cd "$ROOT" && /usr/bin/timeout --signal=TERM --kill-after=30s 1800s "$VENV/bin/python" -u "$client" "$fixture" \
    --base-url "http://127.0.0.1:$port" --model-path "$GGUF" --local-tokenizer-path "$MODEL" \
    --batch-size "$PROMPTS" --input-len "$INPUT_TOKENS" --output-len "$OUTPUT_TOKENS" \
    --dataset-name random --dataset-path /data/sglang-hicache/datasets/ShareGPT_V3_unfiltered_cleaned_split.json \
    --parallel-batch --skip-warmup --seed 42 --temperature 0 --disable-ignore-eos \
    --result-filename "$result" --no-append-to-github-summary) >"$dir/client.log" 2>&1 || client_rc=$?
  if (( client_rc == 0 )); then
    set +e
    "$VENV/bin/python" - "$fixture" "$fixture_manifest" "$result" "$dir/benchmark-summary.json" "$PROMPTS" "$OUTPUT_TOKENS" <<'PY'
import hashlib,json,struct,sys
raw=open(sys.argv[1],'rb').read(); fixture=json.load(open(sys.argv[2])); rows=[json.loads(line) for line in open(sys.argv[3]) if line.strip()]
if len(rows)!=1: raise SystemExit(f'expected one official benchmark result, found {len(rows)}')
r=rows[0]; count=int(sys.argv[5]); input_len=1024
if len(raw)!=count*input_len*8: raise SystemExit(f'input fixture byte length mismatch: {len(raw)}')
ids=struct.unpack(f'<{count*input_len}q',raw)
per_prompt=[hashlib.sha256(struct.pack(f'<{input_len}q',*ids[i*input_len:(i+1)*input_len])).hexdigest() for i in range(count)]
if fixture.get('prompt_sha256')!=per_prompt: raise SystemExit('fixture per-prompt digest mismatch')
r.update({'fixture_sha256':hashlib.sha256(raw).hexdigest(),'fixture_path':sys.argv[1],'result_file':sys.argv[3],'result_count':len(rows),'input_prompts':count,'input_tokens_each':input_len})
json.dump(r,open(sys.argv[4],'w'),indent=2)
if fixture.get('sha256')!=r['fixture_sha256']: raise SystemExit('captured input fixture identity mismatch')
if r.get('batch_size')!=int(sys.argv[5]): raise SystemExit('benchmark batch_size mismatch')
if r.get('input_len')!=1024 or r.get('output_len')!=int(sys.argv[6]): raise SystemExit('benchmark lengths mismatch')
completed=r.get('total_output_tokens')
requested=int(sys.argv[5])*int(sys.argv[6])
early=r.get('num_early_stopped')
if not isinstance(completed,int) or not 0 < completed <= requested:
 raise SystemExit(f'invalid completed output-token count: {completed!r} (maximum requested {requested})')
if not isinstance(early,int) or not 0 <= early <= int(sys.argv[5]):
 raise SystemExit(f'invalid early-stop count: {early!r} (batch {sys.argv[5]})')
r['requested_output_tokens']=requested
r['completed_output_tokens']=completed
r['early_stopped_requests']=early
PY
    client_rc=$?
    set -e
  fi
  if (( client_rc == 0 )); then
    local reference_fixture
    if [[ "$hicache" == 1 ]]; then
      reference_fixture="$OUT/l1/official-input-ids.i64le"
      [[ -s "$reference_fixture" ]] || { echo "L1 fixture missing: $reference_fixture" >&2; return 1; }
    else
      reference_fixture="$fixture"
    fi
    set +e
    "$VENV/bin/python" - "$reference_fixture" "$fixture" "$dir/fixture-comparison.json" "$hicache" <<'PY'
import hashlib,json,sys
left,right=open(sys.argv[1],'rb').read(),open(sys.argv[2],'rb').read()
a,b=hashlib.sha256(left).hexdigest(),hashlib.sha256(right).hexdigest()
comparison={'reference_sha256':a,'current_sha256':b,'identical':left==right,'comparison':'l1-versus-l1+l2' if sys.argv[4]=='1' else 'l1-self-check'}
json.dump(comparison,open(sys.argv[3],'w'),indent=2)
if not comparison['identical']: raise SystemExit('official benchmark inputs differ from their reference')
PY
    client_rc=$?
    set -e
  fi
  curl -fsS --max-time 30 "http://127.0.0.1:$port/metrics" >"$dir/metrics-after.prom" || true
  if [[ "$hicache" == 1 ]]; then
    "$VENV/bin/python" - "$dir/metrics-before.prom" "$dir/metrics-after.prom" "$dir/l2-counter-delta.json" <<'PY'
import json,re,sys
pat=re.compile(r'^(sglang:(?:hicache_backup_tokens_total|load_back_tokens_total|hicache_backup_bytes_total|load_back_bytes_total))(?P<labels>\{[^}]*\})?\s+([0-9.eE+-]+)$')
def parse(path):
 values={}
 for line in open(path,errors='ignore'):
  m=pat.match(line.strip())
  if m: values[(m.group(1),m.group('labels') or '')]=float(m.group(3))
 return values
a,b=parse(sys.argv[1]),parse(sys.argv[2]); json.dump({f'{k[0]}{k[1]}':b.get(k,0)-a.get(k,0) for k in sorted(set(a)|set(b))},open(sys.argv[3],'w'),indent=2)
PY
  fi
  if (( client_rc != 0 )); then echo "CLIENT_OR_VALIDATION_FAILED rc=$client_rc" >"$dir/status.txt"; return "$client_rc"; fi
  stop_service "$ACTIVE_SPID" "$ACTIVE_PORT" "$ACTIVE_DIR"
  echo DONE >"$dir/status.txt"
  flock -u 9; exec 9>&-; LOCK_HELD=0
}

run_arm l1 "$PORT_BASE" 0
flock -u 9; exec 9>&-; LOCK_HELD=0
run_arm l1-l2 "$((PORT_BASE+1))" 1
flock -u 9; exec 9>&-; LOCK_HELD=0
"$VENV/bin/python" "$ROOT/control/sglang-1.0-gemma4-12b-l1-cache-migration/runs/validate-matched-l1-l2-performance.py" "$OUT"
printf 'finished=%s\n' "$(date -Is)" >>"$OUT/intent.txt"
printf 'paired outputs: %s\n' "$OUT"
