#!/usr/bin/env bash
# Bounded native L1+L2+L3 cold-process recovery using the migrated Extent backend.
# Invoke as: timeout --signal=TERM --kill-after=60s 18000s <this-script> <output-dir>.
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-1.0
VENV=/home/ubuntu/venvs/sglang-v1.0-m02
MODEL=/data/sglang-hicache/gemma4-12b/model
GGUF=$MODEL/gemma-4-12b-it-qat-q4_0.gguf
AOT=$ROOT/python/sglang/kernels/aot/python
LOCK=/tmp/f1-r16b-gpu-exclusive.lock
OUT=${1:?usage: run-native-fast-file-baseline.sh <new-output-dir>}
PORT_BASE=${PORT_BASE:-31672}
FULL_TOKENS=${FULL_TOKENS:-1146880}
SWA_TOKENS=${SWA_TOKENS:-40960}
[[ "$FULL_TOKENS" == 1146880 && "$SWA_TOKENS" == 40960 ]] || { echo FROZEN_M02_DEVICE_CAPACITY_OVERRIDE_REFUSED >&2; exit 100; }
SERVER_TIMEOUT=${SERVER_TIMEOUT:-7200}
CLIENT_TIMEOUT=${CLIENT_TIMEOUT:-3600}
WRAPPER_TIMEOUT=${WRAPPER_TIMEOUT:-18000}
MIN_STORAGE_FREE_KB=${MIN_STORAGE_FREE_KB:-8388608}
MIN_STORAGE_FREE_INODES=${MIN_STORAGE_FREE_INODES:-100000}
SGLANG_KERNEL_COMMON_OPS_PATH=/home/ubuntu/workspaces/3rdparty/.s3-build/sgl-kernel-v1m02-sm86-gguf/sm86/common_ops.so
SGLANG_KVCACHEIO_AUX_PATH=$ROOT/control/sglang-1.0-gemma4-12b-l3-extent-migration/runs/kvcacheio-aux/build/lib/sglang_kvcacheio_aux.so
STORAGE_BACKEND=extent
EXTENT_FILE_SIZE=${EXTENT_FILE_SIZE:-8G}
EXTENT_SIZE=${EXTENT_SIZE:-64M}
WRAPPER_PID=$$
[[ -r "$GGUF" && -r "$MODEL/config.json" && -r "$MODEL/tokenizer_config.json" && -r "$MODEL/tokenizer.json" ]] || { echo MODEL_ARTIFACT_MISSING >&2; exit 96; }
[[ -r "$SGLANG_KERNEL_COMMON_OPS_PATH" ]] || { echo COMMON_OPS_ARTIFACT_MISSING >&2; exit 97; }
[[ -r "$SGLANG_KVCACHEIO_AUX_PATH" ]] || { echo KVCACHEIO_AUX_ARTIFACT_MISSING >&2; exit 97; }
[[ ! -e "$OUT" ]] || { echo "OUTPUT_EXISTS $OUT" >&2; exit 94; }
STORAGE_ROOT="$OUT/extent-l3-store"
[[ ! -e "$STORAGE_ROOT" ]] || { echo STORAGE_ROOT_ALREADY_EXISTS >&2; exit 95; }
mkdir -p "$OUT"

cat >"$OUT/intent.txt" <<EOF
purpose=native v1.0 L1+L2+L3 recovery baseline before M04 source changes
task=M04 T001
start=$(date -Is)
head=$(git -C "$ROOT" rev-parse HEAD)
branch=$(git -C "$ROOT" branch --show-current)
command="timeout --signal=TERM --kill-after=60s ${WRAPPER_TIMEOUT}s $(printf '%q ' "$0" "$OUT")"
wrapper_pid=$$
script=$0
script_sha256=$(sha256sum "$0" | awk '{print $1}')
lock=$LOCK
ports=$PORT_BASE,$((PORT_BASE+1))
model=$GGUF
model_size_bytes=$(stat -c %s "$GGUF")
model_sha256=$(sha256sum "$GGUF" | awk '{print $1}')
config_sha256=$(sha256sum "$MODEL/config.json" | awk '{print $1}')
tokenizer_config_sha256=$(sha256sum "$MODEL/tokenizer_config.json" | awk '{print $1}')
tokenizer_sha256=$(sha256sum "$MODEL/tokenizer.json" | awk '{print $1}')
common_ops_path=$SGLANG_KERNEL_COMMON_OPS_PATH
common_ops_sha256=$(sha256sum "$SGLANG_KERNEL_COMMON_OPS_PATH" | awk '{print $1}')
kvcacheio_aux_path=$SGLANG_KVCACHEIO_AUX_PATH
kvcacheio_aux_sha256=$(sha256sum "$SGLANG_KVCACHEIO_AUX_PATH" | awk '{print $1}')
tokenizer=$MODEL
compute=frozen M02 Q4_0 GGUF + Humming + fused eligible Q6_K head/fallback + FP8 E5M2 KV + CTA2 + full decode graph + chunked prefill 2048; no compute-path changes
cache_policy=write_through; backend=extent; layout=page_first_direct; configured_IO=direct (Extent path remains buffered); prefetch=wait_complete; key_scheme=rank-suffix; storage_root=$STORAGE_ROOT; namespace=fresh and isolated; extent_size=$EXTENT_SIZE; file_size=$EXTENT_FILE_SIZE; minimum_free_kb=$MIN_STORAGE_FREE_KB
cache_sizing=frozen M02 device settings: Full max_total_tokens=$FULL_TOKENS, SWA pool env=$SWA_TOKENS; omit --hicache-ratio to preserve accepted host-memory auto-sizing (default request 2.0, resolved from available host-memory budget)
workload=independent deterministic exact 4096/8192 targets; maximum model-derived FP8 KV payload about 1.97 GiB before page/format overhead; require >=8 GiB free; await write-through completion; call official /flush_cache to empty L1/L2; stop normally; restart with same isolated L3 store and fresh pools; repeat exact targets
service_timeout_s=$SERVER_TIMEOUT client_timeout_s=$CLIENT_TIMEOUT wrapper_deadline_s=$WRAPPER_TIMEOUT wrapper_pid=$WRAPPER_PID
expected=write-through backups observed before restart; cold-process request reports L3 storage hit and cached-prefix restore through Host to Device; greedy next-token IDs match prime; both target lengths complete
cleanup=terminate and reap only this wrapper's service process groups; verify ports/GPU/lock and storage artifact identity
EOF

exec 9>"$LOCK"
flock -n 9 || { echo GPU_LOCK_BUSY >"$OUT/status.txt"; exit 90; }
for port in "$PORT_BASE" "$((PORT_BASE+1))"; do
  if ss -ltn | grep -q ":$port\\b"; then echo "PORT_BUSY $port" >"$OUT/status.txt"; exit 91; fi
done
STORAGE_FREE_KB=$(df -Pk "$OUT" | awk 'NR==2 {print $4}')
STORAGE_FREE_INODES=$(df -Pi "$OUT" | awk 'NR==2 {print $4}')
if [[ ! "$STORAGE_FREE_KB" =~ ^[0-9]+$ ]] || (( STORAGE_FREE_KB < MIN_STORAGE_FREE_KB )); then echo "STORAGE_FREE_SPACE_LOW available_kb=$STORAGE_FREE_KB required_kb=$MIN_STORAGE_FREE_KB" >"$OUT/status.txt"; exit 98; fi
if [[ ! "$STORAGE_FREE_INODES" =~ ^[0-9]+$ ]] || (( STORAGE_FREE_INODES < MIN_STORAGE_FREE_INODES )); then echo "STORAGE_FREE_INODES_LOW available=$STORAGE_FREE_INODES required=$MIN_STORAGE_FREE_INODES" >"$OUT/status.txt"; exit 99; fi
mkdir -p "$STORAGE_ROOT"
[[ -z "$(find "$STORAGE_ROOT" -mindepth 1 -print -quit)" ]] || { echo STORAGE_ROOT_NOT_EMPTY >&2; exit 95; }
printf 'storage_free_kb_before=%s\\nstorage_free_inodes_before=%s\\nminimum_free_kb=%s\\n' "$STORAGE_FREE_KB" "$STORAGE_FREE_INODES" "$MIN_STORAGE_FREE_KB" >>"$OUT/intent.txt"
ps -eo pid,ppid,pgid,stat,etime,args >"$OUT/preflight-processes.txt"
ss -ltnp >"$OUT/preflight-listeners.txt" 2>&1 || true
nvidia-smi >"$OUT/preflight-nvidia-smi.txt" 2>&1 || true
ps -eo pid,ppid,pgid,stat,etime,args | grep -E 'sglang.launch_server|benchmark.one_batch_server|native-l3-probe.py|l2_probe.py|t016_l3_probe.py' | grep -v grep >"$OUT/preexisting-workloads.txt" || true
if [[ -s "$OUT/preexisting-workloads.txt" ]]; then echo ACTIVE_WORKLOAD_FOUND >"$OUT/status.txt"; exit 93; fi
GPU_MIB=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | head -1 | tr -d ' ')
if [[ ! "$GPU_MIB" =~ ^[0-9]+$ ]] || (( GPU_MIB > 128 )); then echo "GPU_NOT_IDLE memory_mib=$GPU_MIB" >"$OUT/status.txt"; exit 92; fi
awk '/MemTotal:|MemAvailable:|Shmem:|Mlocked:/{print}' /proc/meminfo >"$OUT/host-memory-before.txt"
MEM_AVAILABLE_KB=$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)
if [[ ! "$MEM_AVAILABLE_KB" =~ ^[0-9]+$ ]] || (( MEM_AVAILABLE_KB < 4194304 )); then echo "HOST_MEMORY_AVAILABLE_LOW available_kb=$MEM_AVAILABLE_KB required_kb=4194304" >"$OUT/status.txt"; exit 101; fi
nvidia-smi --query-gpu=timestamp,name,memory.used,utilization.gpu --format=csv >"$OUT/gpu-before.csv"

export PYTHONNOUSERSITE=1 PYTHONPATH="$ROOT/control/sglang-1.0-gemma4-12b-l3-extent-migration/runs/io-probe:$ROOT/control/sglang-1.0-gemma4-12b-l3-extent-migration/runs/kvcacheio-aux/python:$AOT:$ROOT/python"
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
CUDA=$VENV/lib/python3.12/site-packages/nvidia/cu13
export LD_LIBRARY_PATH="$VENV/lib/python3.12/site-packages/tvm_ffi/lib:$VENV/lib/python3.12/site-packages/torch/lib:$CUDA/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export SGLANG_CACHE_DIR=/data/sglang-hicache/gemma4-12b/cache HF_HOME=/data/sglang-hicache/gemma4-12b/cache/hf-home
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_DATASETS_OFFLINE=1
export SGLANG_GGUF_HUMMING=1 SGLANG_GGUF_FUSED_Q6K_HEAD=1 SGLANG_HUMMING_DECODE_TUNING=cta2
export SGLANG_GEMMA4_SWA_POOL_TOKENS="$SWA_TOKENS" SGLANG_FA2_RAGGED_EXTEND=0
export SGLANG_UNIFIED_RADIX_TREE_CORE_BACKEND=rust SGLANG_RUST_BUILD_MODE=auto
export SGLANG_HICACHE_SKIP_HOST_DUPLICATE_RECLAIM=1
export SGLANG_KERNEL_COMMON_OPS_PATH=/home/ubuntu/workspaces/3rdparty/.s3-build/sgl-kernel-v1m02-sm86-gguf/sm86/common_ops.so
export SGLANG_KVCACHEIO_AUX_PATH="$SGLANG_KVCACHEIO_AUX_PATH"

ACTIVE_PID= ACTIVE_PORT= ACTIVE_DIR= LOCK_HELD=1
stop_service() {
  local spid=$1 port=$2 dir=$3 rc=0
  set +e
  printf 'stop_requested=%s\nstop_target_pid=%s\nstop_mode=USR1 syscall-counter snapshot; launcher-only TERM first; process-group TERM/KILL escalation after grace\n' "$(date -Is)" "$spid" >"$dir/stop.txt"
  ps -eo pid,ppid,pgid,stat,etime,args | awk -v pgid="$spid" 'NR == 1 || $3 == pgid {print}' >"$dir/processes-before-stop.txt"
  while read -r pid; do
    [[ "$pid" =~ ^[0-9]+$ ]] || continue
    kill -USR1 "$pid" 2>/dev/null || true
  done < <(ps -eo pid=,pgid=,args= | awk -v pgid="$spid" '$2 == pgid && ($3 ~ /python/ || $3 ~ /^sglang::/) {print $1}')
  sleep 1
  if compgen -G "$dir/io/io-*.json" >/dev/null; then
    cp "$dir"/io/io-*.json "$dir/"
  fi
  # Let SGLang's launcher coordinate worker shutdown. Signalling the whole
  # process group at once kills the detokenizer before scheduler drain finishes,
  # which makes the launcher interpret normal stop as a child crash (SIGQUIT).
  kill -TERM "$spid" 2>/dev/null
  local server_alive=1
  for _ in $(seq 1 90); do
    if ! kill -0 "$spid" 2>/dev/null; then server_alive=0; break; fi
    local server_state
    server_state=$(ps -o stat= -p "$spid" 2>/dev/null | tr -d ' ')
    if [[ "$server_state" == Z* ]]; then server_alive=0; break; fi
    sleep 1
  done
  if (( server_alive )); then
    printf 'group_term_escalation=%s\n' "$(date -Is)" >>"$dir/stop.txt"
    kill -TERM -- -"$spid" 2>/dev/null
    for _ in $(seq 1 15); do
      if ! kill -0 "$spid" 2>/dev/null; then server_alive=0; break; fi
      local server_state
      server_state=$(ps -o stat= -p "$spid" 2>/dev/null | tr -d ' ')
      if [[ "$server_state" == Z* ]]; then server_alive=0; break; fi
      sleep 1
    done
  fi
  if (( server_alive )); then
    printf 'group_kill_escalation=%s\n' "$(date -Is)" >>"$dir/stop.txt"
    kill -KILL -- -"$spid" 2>/dev/null
  fi
  wait "$spid" 2>/dev/null
  printf 'stop_reaped=%s\n' "$(date -Is)" >>"$dir/stop.txt"
  for _ in $(seq 1 30); do ss -ltn | grep -q ":$port\\b" || break; sleep 1; done
  ss -ltnp | grep ":$port\\b" >"$dir/port-after.txt" 2>&1
  [[ $? -ne 0 ]] || rc=1
  ps -eo pid,ppid,pgid,stat,etime,args | grep -F -- "--port $port" | grep -v grep >"$dir/processes-after.txt" 2>&1
  [[ ! -s "$dir/processes-after.txt" ]] || rc=1
  if [[ -n $ACTIVE_PID && $ACTIVE_PID == "$spid" ]]; then ACTIVE_PID= ACTIVE_PORT= ACTIVE_DIR=; fi
  set -e
  return "$rc"
}
cleanup() {
  local rc=$? cleanup_rc=0
  trap - EXIT INT TERM
  set +e
  if [[ -n "$ACTIVE_PID" ]]; then stop_service "$ACTIVE_PID" "$ACTIVE_PORT" "$ACTIVE_DIR" || cleanup_rc=$?; fi
  nvidia-smi --query-gpu=timestamp,memory.used,utilization.gpu --format=csv >"$OUT/gpu-after.csv"
  awk '/MemTotal:|MemAvailable:|Shmem:|Mlocked:/{print}' /proc/meminfo >"$OUT/host-memory-after.txt"
  if (( LOCK_HELD )); then flock -u 9; LOCK_HELD=0; fi
  printf 'end=%s exit=%s cleanup_exit=%s\n' "$(date -Is)" "$rc" "$cleanup_rc" >>"$OUT/intent.txt"
  if (( rc == 0 && cleanup_rc != 0 )); then rc=$cleanup_rc; fi
  exit "$rc"
}
trap cleanup EXIT
trap 'exit 143' TERM
trap 'exit 130' INT

start_service() {
  local arm=$1 port=$2 dir="$OUT/$1"
  mkdir -p "$dir"
  local -a args=(
    --model-path "$GGUF" --tokenizer-path "$MODEL" --served-model-name gemma4-12b
    --host 127.0.0.1 --port "$port" --tp-size 1 --device cuda
    --kv-cache-dtype fp8_e5m2 --attention-backend triton --mem-fraction-static .96
    --max-total-tokens "$FULL_TOKENS" --context-length 32768 --max-running-requests 32
    --swa-full-tokens-ratio .8 --cuda-graph-backend-decode full --cuda-graph-max-bs-decode 32
    --disable-prefill-cuda-graph --chunked-prefill-size 2048
    --trust-remote-code --load-format gguf --skip-server-warmup --enable-metrics --log-level info
    --enable-hierarchical-cache --hicache-write-policy write_through
    --hicache-io-backend direct --hicache-mem-layout page_first_direct
    --hicache-host-memory-mode cache
    --hicache-storage-backend "$STORAGE_BACKEND" --hicache-storage-key-scheme rank-suffix
    --hicache-storage-prefetch-policy wait_complete
    --hicache-storage-backend-extra-config "{\"storage_dir\":\"$STORAGE_ROOT\",\"extent_size\":\"$EXTENT_SIZE\",\"file_size\":\"$EXTENT_FILE_SIZE\",\"wal_checkpoint_seconds\":0}"
  )
  printf '%q ' "$VENV/bin/python" -m sglang.launch_server "${args[@]}" >"$dir/launch-argv.txt"; echo >>"$dir/launch-argv.txt"
  printf 'arm=%s\nport=%s\nstarted=%s\nwrapper_pid=%s\n' "$arm" "$port" "$(date -Is)" "$$" >"$dir/manifest.txt"
  printf 'pythonpath=%s\n' "$PYTHONPATH" >>"$dir/manifest.txt"
  export SGLANG_L3_IO_TRACE_DIR="$dir/io"
  export SGLANG_L3_IO_TRACE_ROOT="$STORAGE_ROOT"
  mkdir -p "$SGLANG_L3_IO_TRACE_DIR"
  setsid /usr/bin/timeout --signal=TERM --kill-after=45s "$SERVER_TIMEOUT" "$VENV/bin/python" -m sglang.launch_server "${args[@]}" >"$dir/server.log" 2>&1 &
  ACTIVE_PID=$!; ACTIVE_PORT=$port; ACTIVE_DIR=$dir
  printf 'server_process_group=%s\n' "$ACTIVE_PID" >>"$dir/manifest.txt"
  local ready=0
  for _ in $(seq 1 1200); do
    if curl -fsS --max-time 2 "http://127.0.0.1:$port/health_generate" >"$dir/health.json" 2>/dev/null; then ready=1; break; fi
    kill -0 "$ACTIVE_PID" 2>/dev/null || break
    sleep 1
  done
  if (( ! ready )); then
    echo SERVER_READY_FAILED >"$dir/status.txt"
    tail -120 "$dir/server.log" >"$dir/server-tail-on-failure.txt"
    return 2
  fi
  curl -fsS --max-time 30 "http://127.0.0.1:$port/server_info" >"$dir/server-info.json"
  curl -fsS --max-time 30 "http://127.0.0.1:$port/metrics" >"$dir/metrics-before.prom" || true
  "$VENV/bin/python" - "$dir/server-info.json" "$dir/server-capacity.json" "$FULL_TOKENS" "$SWA_TOKENS" "$STORAGE_BACKEND" <<'PY'
import json,sys
info=json.load(open(sys.argv[1])); state=info.get('internal_states',[{}])[0]; mem=state.get('memory_usage',{})
out={'enable_hierarchical_cache':state.get('enable_hierarchical_cache'),'hicache_storage_backend':state.get('hicache_storage_backend'),'hicache_storage_prefetch_policy':state.get('hicache_storage_prefetch_policy'),'hicache_write_policy':state.get('hicache_write_policy'),'hicache_io_backend':state.get('hicache_io_backend'),'hicache_mem_layout':state.get('hicache_mem_layout'),'hicache_host_memory_mode':state.get('hicache_host_memory_mode'),'hicache_ratio':state.get('hicache_ratio'),'hicache_host_memory_fraction':state.get('hicache_host_memory_fraction'),'max_total_tokens':state.get('max_total_tokens'),'max_running_requests':state.get('max_running_requests'),'swa_full_tokens_ratio':state.get('swa_full_tokens_ratio'),'token_capacity':mem.get('token_capacity'),'token_capacity_swa':mem.get('token_capacity_swa'),'kv_cache_dtype':state.get('kv_cache_dtype'),'cuda_graph_backend_decode':state.get('cuda_graph_backend_decode'),'chunked_prefill_size':state.get('chunked_prefill_size'),'context_length':state.get('context_length'),'mem_fraction_static':state.get('mem_fraction_static'),'requested_full_diagnostic':int(sys.argv[3]),'requested_swa_diagnostic':int(sys.argv[4]),'selected_backend':sys.argv[5]}
json.dump(out,open(sys.argv[2],'w'),indent=2)
checks={'enable_hierarchical_cache':True,'hicache_storage_backend':sys.argv[5],'hicache_write_policy':'write_through','hicache_io_backend':'direct','hicache_mem_layout':'page_first_direct','hicache_host_memory_mode':'cache','kv_cache_dtype':'fp8_e5m2','cuda_graph_backend_decode':'full','chunked_prefill_size':2048,'context_length':32768,'mem_fraction_static':0.96,'max_total_tokens':int(sys.argv[3])}
for key,value in checks.items():
 if state.get(key)!=value: raise SystemExit(f'{key} mismatch: {state.get(key)!r} != {value!r}')
if not isinstance(out['token_capacity'],int) or out['token_capacity']!=1123829: raise SystemExit('frozen M02 Full device capacity not realized: {!r}'.format(out['token_capacity']))
if not isinstance(out['token_capacity_swa'],int) or out['token_capacity_swa']!=40960: raise SystemExit('frozen M02 SWA device capacity not realized: {!r}'.format(out['token_capacity_swa']))
if not isinstance(out['hicache_ratio'],(float,int)) or not 0 < out['hicache_ratio'] <= 2.0: raise SystemExit(f'host auto-sizing ratio invalid: {out["hicache_ratio"]!r}')
if int(sys.argv[3]) != 1146880 or int(sys.argv[4]) != 40960: raise SystemExit('frozen M02 device capacity settings were changed')
if out['max_running_requests'] != 32: raise SystemExit(f'frozen M02 max_running_requests differs: {out["max_running_requests"]!r} != 32')
if out['swa_full_tokens_ratio'] != 0.8: raise SystemExit(f'frozen M02 SWA ratio differs: {out["swa_full_tokens_ratio"]!r} != 0.8')
PY
  grep -E 'Allocating full hierarchical KV host pool:|Allocating swa hierarchical KV host pool:' "$dir/server.log" >"$dir/host-pool-lines.txt" || true
  grep -E 'HiCache auto-sizing:' "$dir/server.log" >"$dir/host-auto-sizing-lines.txt" || true
  "$VENV/bin/python" - "$dir/host-pool-lines.txt" "$dir/host-auto-sizing-lines.txt" "$dir/server-capacity.json" <<'PY'
import json,re,sys
lines=open(sys.argv[1]).read(); auto=open(sys.argv[2]).read(); data=json.load(open(sys.argv[3]))
for name in ('full','swa'):
 m=re.search(rf'Allocating {name} hierarchical KV host pool: (\d+) tokens, ([0-9.]+) GB host memory\.',lines)
 if m:
  data[f'host_capacity_{name}']=int(m.group(1)); data[f'host_memory_{name}_gb']=float(m.group(2))
m=re.search(r'HiCache auto-sizing: ratio ([0-9.]+) -> ([0-9.]+);',auto)
if m: data['hicache_auto_sizing']={'requested_ratio':float(m.group(1)),'effective_ratio_from_log':float(m.group(2)),'log_line':auto.strip()}
json.dump(data,open(sys.argv[3],'w'),indent=2)
PY
  "$VENV/bin/python" - "$dir/server-capacity.json" <<'PY'
import json,sys
from pathlib import Path
cap=json.load(open(sys.argv[1])); meminfo={}
for line in Path('/proc/meminfo').read_text().splitlines():
 key,_,value=line.partition(':')
 if key in {'MemTotal','MemAvailable','Shmem','Mlocked'}: meminfo[key]=value.strip()
cap['host_memory_after_pool_meminfo']=meminfo
cap['host_memory_required_gb']=sum(cap.get(f'host_memory_{name}_gb',0) for name in ('full','swa'))
json.dump(cap,open(sys.argv[1],'w'),indent=2)
if not cap.get('host_capacity_full') or not cap.get('host_capacity_swa'):
 raise SystemExit('realized Full/SWA Host pool capacities missing')
auto=cap.get('hicache_auto_sizing')
if not auto or auto['requested_ratio'] != 2.0:
 raise SystemExit(f'accepted host-memory auto-sizing was not observed: {auto!r}')
if abs(auto['effective_ratio_from_log']-cap['hicache_ratio']) > 0.002:
 raise SystemExit(f'effective Host ratio mismatch: server={cap["hicache_ratio"]} log={auto["effective_ratio_from_log"]}')
PY
}

run_client() {
  local arm=$1 port=$2 action=$3 dir="$OUT/$1"
  local vars=("$port" "$action" "$dir/probe.json")
  NATIVE_L3_BACKEND="$STORAGE_BACKEND" PYTHONPATH="$ROOT/python:$AOT" PYTHONNOUSERSITE=1 /usr/bin/timeout --signal=TERM --kill-after=30s "$CLIENT_TIMEOUT" "$VENV/bin/python" -u "$ROOT/control/sglang-1.0-gemma4-12b-l3-extent-migration/runs/native-l3-probe.py" "${vars[@]}" >"$dir/client.log" 2>&1
  curl -fsS --max-time 30 "http://127.0.0.1:$port/metrics" >"$dir/metrics-after.prom" || true
  grep -E 'storage_hit=|disposition=RESTORE|load_back_num_|backup_num_|HiCache(FastFile|File)|Prefill batch|Allocating .*hierarchical KV host pool' "$dir/server.log" >"$dir/cache-evidence.log" || true
  find "$STORAGE_ROOT" -maxdepth 3 -type f -printf '%p %s bytes\n' | sort >"$dir/storage-files.txt"
  du -sh "$STORAGE_ROOT" >"$dir/storage-disk-usage.txt"
  "$VENV/bin/python" - "$dir/metrics-before.prom" "$dir/metrics-after.prom" "$dir/storage-metrics-delta.json" <<'PY'
import json,re,sys
pat=re.compile(r'^(sglang:[^ {]*(?:hicache|storage|load_back|backup)[^ {]*)(?:\{[^}]*\})?\s+([0-9.eE+-]+)$')
def parse(path):
 out={}
 for line in open(path,errors='ignore'):
  m=pat.match(line.strip())
  if m: out[m.group(1)]=out.get(m.group(1),0)+float(m.group(2))
 return out
a,b=parse(sys.argv[1]),parse(sys.argv[2]); json.dump({k:b.get(k,0)-a.get(k,0) for k in sorted(set(a)|set(b))},open(sys.argv[3],'w'),indent=2)
PY
}

# Prime two independent prompts in one process, drain visible backups, then stop normally.
start_service prime "$PORT_BASE"
run_client prime "$PORT_BASE" prime
"$VENV/bin/python" - "$OUT/prime/probe.json" "$OUT/prime/server-capacity.json" <<'PY'
import json,sys
probe=json.load(open(sys.argv[1])); cap=json.load(open(sys.argv[2]))
if len(probe.get('targets',[]))!=2: raise SystemExit('prime did not complete both prefix targets')
if probe.get('metrics_after_flush',{}).get('sglang:backuped_tokens_total',0)<=probe.get('metrics_before',{}).get('sglang:backuped_tokens_total',0): raise SystemExit('prime did not observe write-through storage backup through /flush_cache')
if not cap.get('host_capacity_full') or not cap.get('host_capacity_swa'): raise SystemExit('realized Host pool capacities unavailable')
if probe.get('run_identity',{}).get('backend') != cap.get('selected_backend'): raise SystemExit('probe backend does not match server backend')
if 'cache flushed' not in probe.get('flush_cache_response',{}).get('text','').lower(): raise SystemExit('prime did not flush L1/L2 before shutdown')
PY
stop_service "$ACTIVE_PID" "$ACTIVE_PORT" "$ACTIVE_DIR"
ACTIVE_PID= ACTIVE_PORT= ACTIVE_DIR=
echo PRIME_STOPPED_NORMALLY >"$OUT/prime/status.txt"

# Cold runtime restart, retaining only the isolated official storage namespace.
start_service restore "$((PORT_BASE+1))"
run_client restore "$((PORT_BASE+1))" restore
stop_service "$ACTIVE_PID" "$ACTIVE_PORT" "$ACTIVE_DIR"
ACTIVE_PID= ACTIVE_PORT= ACTIVE_DIR=
echo RESTORE_STOPPED_NORMALLY >"$OUT/restore/status.txt"

"$VENV/bin/python" - "$OUT/prime/probe.json" "$OUT/restore/probe.json" "$OUT/restore-verdict.json" <<'PY'
import json,sys
prime=json.load(open(sys.argv[1])); restore=json.load(open(sys.argv[2])); p={x['target_tokens']:x for x in prime['targets']}; r={x['target_tokens']:x for x in restore['targets']}; verdict={'same_prefix_lengths':sorted(set(p)&set(r)),'prime':prime.get('run_identity'),'restore':restore.get('run_identity'),'targets':[]}
for n in sorted(set(p)&set(r)):
 a,b=p[n],r[n]; item={'target_tokens':n,'same_input_sha256':a['input_sha256']==b['input_sha256'],'prime_cached_tokens':a.get('cached_tokens'),'restore_cached_tokens':b.get('cached_tokens'),'prime_output_ids':a.get('output_ids'),'restore_output_ids':b.get('output_ids'),'same_greedy_output_ids':a.get('output_ids')==b.get('output_ids'),'restore_storage_hit_tokens':b.get('storage_cached_tokens',0),'restore_host_hit_tokens':b.get('host_cached_tokens',0),'restore_device_hit_tokens':b.get('device_cached_tokens',0),'restore_prefetched_tokens':b.get('restore_prefetched_tokens',0),'restore_load_back_tokens':b.get('restore_load_back_tokens',0),'restore_storage_hit_observed':b.get('restore_storage_hit_observed',False),'restore_host_hit_observed':b.get('restore_host_hit_observed',False),'restore_device_load_back_observed':b.get('restore_device_load_back_observed',False),'restore_cached_prefix':(b.get('cached_tokens') or 0)>=n-2,'restore_first_token_latency_s':b.get('first_token_latency_s')}; verdict['targets'].append(item)
verdict['pass']=len(verdict['targets'])==2 and all(x['same_input_sha256'] and x['same_greedy_output_ids'] and x['restore_cached_prefix'] and x['restore_storage_hit_observed'] and x['restore_host_hit_observed'] and x['restore_device_load_back_observed'] for x in verdict['targets'])
json.dump(verdict,open(sys.argv[3],'w'),indent=2); print(json.dumps(verdict,indent=2))
if not verdict['pass']: raise SystemExit(2)
PY
printf 'selected_backend=%s\nextent_size=%s\nfile_size=%s\n' "$STORAGE_BACKEND" "$EXTENT_SIZE" "$EXTENT_FILE_SIZE" >>"$OUT/intent.txt"
printf 'storage_free_kb_after=%s\nstorage_free_inodes_after=%s\n' "$(df -Pk "$OUT" | awk 'NR==2 {print $4}')" "$(df -Pi "$OUT" | awk 'NR==2 {print $4}')" >>"$OUT/intent.txt"
printf 'DONE\n' >"$OUT/status.txt"
