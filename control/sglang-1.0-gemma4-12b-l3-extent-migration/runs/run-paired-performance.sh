#!/usr/bin/env bash
# Matched fresh-process L3 write + cold/warm restore comparison.
# Invoke under an explicit wrapper deadline:
# timeout --signal=TERM --kill-after=60s 18000s <script> <output-dir>
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-1.0
VENV=/home/ubuntu/venvs/sglang-v1.0-m02
MODEL=/data/sglang-hicache/gemma4-12b/model
GGUF=$MODEL/gemma-4-12b-it-qat-q4_0.gguf
AOT=$ROOT/python/sglang/kernels/aot/python
LOCK=/tmp/f1-r16b-gpu-exclusive.lock
OUT=${1:?usage: run-paired-performance.sh <new-output-dir>}
RESUME=${RESUME:-0}
[[ "$RESUME" == 0 || "$RESUME" == 1 ]] || { echo "INVALID_RESUME=$RESUME" >&2; exit 102; }
PORT_BASE=${PORT_BASE:-31676}
FULL_TOKENS=${FULL_TOKENS:-1146880}
SWA_TOKENS=${SWA_TOKENS:-40960}
[[ "$FULL_TOKENS" == 1146880 && "$SWA_TOKENS" == 40960 ]] || { echo FROZEN_M02_DEVICE_CAPACITY_OVERRIDE_REFUSED >&2; exit 100; }
SERVER_TIMEOUT=${SERVER_TIMEOUT:-7200}
CLIENT_TIMEOUT=${CLIENT_TIMEOUT:-3600}
WRAPPER_TIMEOUT=${WRAPPER_TIMEOUT:-18000}
MIN_STORAGE_FREE_KB=${MIN_STORAGE_FREE_KB:-8388608}
MIN_STORAGE_FREE_INODES=${MIN_STORAGE_FREE_INODES:-100000}
COMMON_OPS=/home/ubuntu/workspaces/3rdparty/.s3-build/sgl-kernel-v1m02-sm86-gguf/sm86/common_ops.so
AUX_OPS=$ROOT/control/sglang-1.0-gemma4-12b-l3-extent-migration/runs/kvcacheio-aux/build/lib/sglang_kvcacheio_aux.so
RUNS=$ROOT/control/sglang-1.0-gemma4-12b-l3-extent-migration/runs
WRAPPER_PID=$$
[[ -r "$GGUF" && -r "$MODEL/config.json" && -r "$MODEL/tokenizer_config.json" && -r "$MODEL/tokenizer.json" ]] || { echo MODEL_ARTIFACT_MISSING >&2; exit 96; }
[[ -r "$COMMON_OPS" && -r "$AUX_OPS" ]] || { echo KERNEL_ARTIFACT_MISSING >&2; exit 97; }
[[ -d "$OUT" && -f "$OUT/intent.txt" && ( ! -e "$OUT/status.txt" || ( "$RESUME" == 1 && ( "$(<"$OUT/status.txt")" == GPU_LOCK_BUSY || "$(<"$OUT/status.txt")" == DONE ) ) ) ]] || { echo "OUTPUT_DIR_OR_INTENT_INVALID $OUT" >&2; exit 94; }
for backend in fast_file extent; do
  mkdir -p "$OUT/$backend"
  storage_root="$OUT/$backend/storage"
  if [[ "$RESUME" == 0 ]]; then
    [[ ! -e "$storage_root" ]] || { echo "STORAGE_ROOT_EXISTS $storage_root" >&2; exit 95; }
    mkdir -p "$storage_root"
  else
    [[ -d "$storage_root" ]] || mkdir -p "$storage_root"
  fi
done

if [[ "$RESUME" == 0 ]]; then cat >>"$OUT/intent.txt" <<EOF
started=$(date -Is)
head=$(git -C "$ROOT" rev-parse HEAD)
branch=$(git -C "$ROOT" branch --show-current)
wrapper_pid=$WRAPPER_PID
script=$0
script_sha256=$(sha256sum "$0" | awk '{print $1}')
lock=$LOCK
ports=$PORT_BASE,$((PORT_BASE+1))
model=$GGUF
model_sha256=$(sha256sum "$GGUF" | awk '{print $1}')
common_ops_sha256=$(sha256sum "$COMMON_OPS" | awk '{print $1}')
kvcacheio_aux_sha256=$(sha256sum "$AUX_OPS" | awk '{print $1}')
EOF
else printf 'resume_started=%s\nresume_wrapper_pid=%s\nresume_script_sha256=%s\n' "$(date -Is)" "$$" "$(sha256sum "$0" | awk '{print $1}')" >>"$OUT/intent.txt"; fi

exec 9>"$LOCK"
flock -n 9 || { echo GPU_LOCK_BUSY >"$OUT/status.txt"; exit 90; }
for port in "$PORT_BASE" "$((PORT_BASE+1))"; do
  if ss -ltn | grep -q ":$port\\b"; then echo "PORT_BUSY $port" >"$OUT/status.txt"; exit 91; fi
done
ps -eo pid,ppid,pgid,stat,etime,args >"$OUT/preflight-processes.txt"
ss -ltnp >"$OUT/preflight-listeners.txt" 2>&1 || true
nvidia-smi >"$OUT/preflight-nvidia-smi.txt" 2>&1 || true
ps -eo pid,ppid,pgid,stat,etime,args | grep -E 'sglang.launch_server|benchmark.one_batch_server|native-l3-probe.py|l2_probe.py|t016_l3_probe.py' | grep -v grep >"$OUT/preexisting-workloads.txt" || true
if [[ -s "$OUT/preexisting-workloads.txt" ]]; then echo ACTIVE_WORKLOAD_FOUND >"$OUT/status.txt"; exit 93; fi
GPU_MIB=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | head -1 | tr -d ' ')
if [[ ! "$GPU_MIB" =~ ^[0-9]+$ ]] || (( GPU_MIB > 128 )); then echo "GPU_NOT_IDLE memory_mib=$GPU_MIB" >"$OUT/status.txt"; exit 92; fi
FREE_KB=$(df -Pk "$OUT" | awk 'NR==2 {print $4}')
FREE_INODES=$(df -Pi "$OUT" | awk 'NR==2 {print $4}')
if [[ ! "$FREE_KB" =~ ^[0-9]+$ ]] || (( FREE_KB < MIN_STORAGE_FREE_KB )); then echo "STORAGE_FREE_SPACE_LOW available_kb=$FREE_KB required_kb=$MIN_STORAGE_FREE_KB" >"$OUT/status.txt"; exit 98; fi
if [[ ! "$FREE_INODES" =~ ^[0-9]+$ ]] || (( FREE_INODES < MIN_STORAGE_FREE_INODES )); then echo "STORAGE_FREE_INODES_LOW available=$FREE_INODES required=$MIN_STORAGE_FREE_INODES" >"$OUT/status.txt"; exit 99; fi
MEM_AVAILABLE_KB=$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)
if [[ ! "$MEM_AVAILABLE_KB" =~ ^[0-9]+$ ]] || (( MEM_AVAILABLE_KB < 4194304 )); then echo "HOST_MEMORY_AVAILABLE_LOW available_kb=$MEM_AVAILABLE_KB required_kb=4194304" >"$OUT/status.txt"; exit 101; fi
printf 'storage_free_kb_before=%s\nstorage_free_inodes_before=%s\nhost_mem_available_kb_before=%s\n' "$FREE_KB" "$FREE_INODES" "$MEM_AVAILABLE_KB" >>"$OUT/intent.txt"
nvidia-smi --query-gpu=timestamp,name,memory.used,utilization.gpu --format=csv >"$OUT/gpu-before.csv"
awk '/MemTotal:|MemAvailable:|Shmem:|Mlocked:/{print}' /proc/meminfo >"$OUT/host-memory-before.txt"

export PYTHONNOUSERSITE=1 PYTHONPATH="$RUNS/io-probe:$RUNS/kvcacheio-aux/python:$AOT:$ROOT/python"
# The host installs /usr/lib/python3.12/sitecustomize.py, which shadows a
# sitecustomize.py found later on PYTHONPATH. usercustomize runs after it and
# explicitly loads our root-scoped tracer in the server and spawned workers.
export PYTHONUSERBASE="$RUNS/io-probe/userbase"
mkdir -p "$PYTHONUSERBASE/lib/python3.12/site-packages"
ln -sfn "$RUNS/io-probe/usercustomize.py" "$PYTHONUSERBASE/lib/python3.12/site-packages/usercustomize.py"
export PYTHONPATH="$RUNS/io-probe:$RUNS/kvcacheio-aux/python:$AOT:$ROOT/python"
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
CUDA=$VENV/lib/python3.12/site-packages/nvidia/cu13
export LD_LIBRARY_PATH="$VENV/lib/python3.12/site-packages/tvm_ffi/lib:$VENV/lib/python3.12/site-packages/torch/lib:$CUDA/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export SGLANG_CACHE_DIR=/data/sglang-hicache/gemma4-12b/cache HF_HOME=/data/sglang-hicache/gemma4-12b/cache/hf-home
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_DATASETS_OFFLINE=1
export SGLANG_GGUF_HUMMING=1 SGLANG_GGUF_FUSED_Q6K_HEAD=1 SGLANG_HUMMING_DECODE_TUNING=cta2
export SGLANG_GEMMA4_SWA_POOL_TOKENS="$SWA_TOKENS" SGLANG_FA2_RAGGED_EXTEND=0
export SGLANG_UNIFIED_RADIX_TREE_CORE_BACKEND=rust SGLANG_RUST_BUILD_MODE=auto
export SGLANG_HICACHE_SKIP_HOST_DUPLICATE_RECLAIM=1
export SGLANG_L3_NATIVE_WRITE_PATH=0
export SGLANG_KERNEL_COMMON_OPS_PATH="$COMMON_OPS" SGLANG_KVCACHEIO_AUX_PATH="$AUX_OPS"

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
  if compgen -G "$dir/io/io-*.json" >/dev/null; then cp "$dir"/io/io-*.json "$dir/"; fi
  # Let SGLang's launcher coordinate worker shutdown first.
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
  local backend=$1 port=$2 arm=$3 dir=$4
  local storage_root="$OUT/$backend/storage"
  mkdir -p "$dir" "$dir/io"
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
    --hicache-storage-backend "$backend" --hicache-storage-key-scheme rank-suffix
    --hicache-storage-prefetch-policy wait_complete
  )
  if [[ "$backend" == fast_file ]]; then
    args+=(--hicache-storage-backend-extra-config "{\"file_storage_path\":\"$storage_root\",\"enable_metadata_cache\":false}")
  else
    args+=(--hicache-storage-backend-extra-config "{\"storage_dir\":\"$storage_root\",\"extent_size\":\"64M\",\"file_size\":\"8G\",\"wal_checkpoint_seconds\":0}")
  fi
  printf '%q ' "$VENV/bin/python" -m sglang.launch_server "${args[@]}" >"$dir/launch-argv.txt"; echo >>"$dir/launch-argv.txt"
  printf 'backend=%s\narm=%s\nport=%s\nstarted=%s\nwrapper_pid=%s\nstorage_root=%s\n' "$backend" "$arm" "$port" "$(date -Is)" "$$" "$storage_root" >"$dir/manifest.txt"
  printf 'pythonpath=%s\n' "$PYTHONPATH" >>"$dir/manifest.txt"
  export SGLANG_L3_IO_TRACE_DIR="$dir/io" SGLANG_L3_IO_TRACE_ROOT="$storage_root"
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
    tail -160 "$dir/server.log" >"$dir/server-tail-on-failure.txt"
    return 2
  fi
  curl -fsS --max-time 30 "http://127.0.0.1:$port/server_info" >"$dir/server-info.json"
  curl -fsS --max-time 30 "http://127.0.0.1:$port/metrics" >"$dir/metrics-before.prom"
  "$VENV/bin/python" - "$dir/server-info.json" "$dir/server-capacity.json" "$FULL_TOKENS" "$SWA_TOKENS" "$backend" <<'PY'
import json,sys
info=json.load(open(sys.argv[1])); state=info.get('internal_states',[{}])[0]; mem=state.get('memory_usage',{})
out={'enable_hierarchical_cache':state.get('enable_hierarchical_cache'),'hicache_storage_backend':state.get('hicache_storage_backend'),'hicache_storage_prefetch_policy':state.get('hicache_storage_prefetch_policy'),'hicache_write_policy':state.get('hicache_write_policy'),'hicache_io_backend':state.get('hicache_io_backend'),'hicache_mem_layout':state.get('hicache_mem_layout'),'hicache_host_memory_mode':state.get('hicache_host_memory_mode'),'hicache_ratio':state.get('hicache_ratio'),'max_total_tokens':state.get('max_total_tokens'),'max_running_requests':state.get('max_running_requests'),'swa_full_tokens_ratio':state.get('swa_full_tokens_ratio'),'token_capacity':mem.get('token_capacity'),'token_capacity_swa':mem.get('token_capacity_swa'),'kv_cache_dtype':state.get('kv_cache_dtype'),'cuda_graph_backend_decode':state.get('cuda_graph_backend_decode'),'chunked_prefill_size':state.get('chunked_prefill_size'),'context_length':state.get('context_length'),'mem_fraction_static':state.get('mem_fraction_static'),'selected_backend':sys.argv[5]}
json.dump(out,open(sys.argv[2],'w'),indent=2)
checks={'enable_hierarchical_cache':True,'hicache_storage_backend':sys.argv[5],'hicache_write_policy':'write_through','hicache_io_backend':'direct','hicache_mem_layout':'page_first_direct','kv_cache_dtype':'fp8_e5m2','cuda_graph_backend_decode':'full','chunked_prefill_size':2048,'context_length':32768,'mem_fraction_static':0.96,'max_total_tokens':int(sys.argv[3]),'max_running_requests':32,'swa_full_tokens_ratio':0.8}
for key,value in checks.items():
 if state.get(key)!=value: raise SystemExit(f'{key} mismatch: {state.get(key)!r} != {value!r}')
if out['token_capacity'] != 1123829 or out['token_capacity_swa'] != 40960: raise SystemExit(f'frozen M02 device capacities differ: {out["token_capacity"]}, {out["token_capacity_swa"]}')
PY
  grep -E 'Allocating full hierarchical KV host pool:|Allocating swa hierarchical KV host pool:|HiCache auto-sizing:' "$dir/server.log" >"$dir/host-sizing.txt" || true
  awk '/MemTotal:|MemAvailable:|Shmem:|Mlocked:/{print}' /proc/meminfo >"$dir/host-memory-after-pool.txt"
}

run_probe() {
  local backend=$1 port=$2 phase=$3 dir=$4 probe_rc=0
  env -u SGLANG_L3_IO_TRACE_DIR -u SGLANG_L3_IO_TRACE_ROOT \
    NATIVE_L3_BACKEND="$backend" PYTHONPATH="$ROOT/python:$AOT" PYTHONNOUSERSITE=1 \
    /usr/bin/timeout --signal=TERM --kill-after=30s "$CLIENT_TIMEOUT" \
    "$VENV/bin/python" -u "$RUNS/native-l3-probe.py" "$port" "$phase" "$dir/probe.json" \
    >"$dir/client.log" 2>&1 || probe_rc=$?
  # Preserve metrics even on probe failure, but never let the caller mark this
  # phase complete just because the telemetry snapshot succeeded.
  curl -fsS --max-time 30 "http://127.0.0.1:$port/metrics" >"$dir/metrics-after.prom" || return $?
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
  return "$probe_rc"
}

snapshot_and_stop() {
  local backend=$1 port=$2 dir=$3
  ps -eo pid,ppid,pgid,stat,etime,args | awk -v pgid="$ACTIVE_PID" 'NR == 1 || $3 == pgid {print}' >"$dir/processes-before-stop.txt"
  while read -r pid; do [[ "$pid" =~ ^[0-9]+$ ]] && kill -USR1 "$pid" 2>/dev/null || true; done < <(ps -eo pid=,pgid=,args= | awk -v pgid="$ACTIVE_PID" '$2 == pgid && ($3 ~ /python/ || $3 ~ /^sglang::/) {print $1}')
  sleep 1
  if compgen -G "$dir/io/io-*.json" >/dev/null; then cp "$dir"/io/io-*.json "$dir/"; fi
  stop_service "$ACTIVE_PID" "$port" "$dir"
  ACTIVE_PID= ACTIVE_PORT= ACTIVE_DIR=
}

for backend in fast_file extent; do
  root="$OUT/$backend/storage"
  phase1="$OUT/$backend/prime"
  phase2="$OUT/$backend/restore-post-prime"
  phase3="$OUT/$backend/restore-warm-repeat"
  mkdir -p "$phase1" "$phase2" "$phase3"
  if [[ "$backend" == fast_file ]]; then
    port=$PORT_BASE
  else
    port=$((PORT_BASE+1))
  fi
  if [[ ! -f "$phase1/status.txt" ]]; then
    if [[ -n "$(find "$root" -mindepth 1 -print -quit)" ]]; then echo "STORAGE_ROOT_NOT_EMPTY $root" >&2; exit 95; fi
  fi
  phase_free_kb=$(df -Pk "$OUT" | awk 'NR==2 {print $4}')
  phase_free_inodes=$(df -Pi "$OUT" | awk 'NR==2 {print $4}')
  if [[ ! "$phase_free_kb" =~ ^[0-9]+$ ]] || (( phase_free_kb < MIN_STORAGE_FREE_KB )); then echo "STORAGE_FREE_SPACE_LOW available_kb=$phase_free_kb required_kb=$MIN_STORAGE_FREE_KB" >&2; exit 98; fi
  if [[ ! "$phase_free_inodes" =~ ^[0-9]+$ ]] || (( phase_free_inodes < MIN_STORAGE_FREE_INODES )); then echo "STORAGE_FREE_INODES_LOW available=$phase_free_inodes required=$MIN_STORAGE_FREE_INODES" >&2; exit 99; fi

  # Prime exact prompts; captures matched prompt/decode timing and every storage syscall.
  if [[ "$RESUME" == 1 && -f "$phase1/status.txt" ]]; then
    echo "RESUME_SKIP_PRIME backend=$backend" >>"$OUT/intent.txt"
  else
  start_service "$backend" "$port" prime "$phase1"
  run_probe "$backend" "$port" prime "$phase1"
  "$VENV/bin/python" - "$phase1/probe.json" "$phase1/server-capacity.json" <<'PY'
import json,sys
p=json.load(open(sys.argv[1])); cap=json.load(open(sys.argv[2]))
if len(p.get('targets',[]))!=2 or p.get('metrics_after_flush',{}).get('sglang:backuped_tokens_total',0)<=p.get('metrics_before',{}).get('sglang:backuped_tokens_total',0): raise SystemExit('prime prompt/backups incomplete')
if 'cache flushed' not in p.get('flush_cache_response',{}).get('text','').lower(): raise SystemExit('L1/L2 flush incomplete')
if cap.get('hicache_storage_backend') != p.get('run_identity',{}).get('backend'): raise SystemExit('backend identity mismatch')
if cap.get('token_capacity') != 1123829 or cap.get('token_capacity_swa') != 40960: raise SystemExit('frozen M02 device capacities differ')
if cap.get('max_running_requests') != 32 or cap.get('swa_full_tokens_ratio') != 0.8: raise SystemExit('frozen M02 scheduler/cache settings differ')
PY
  find "$root" -maxdepth 3 -type f -printf '%p %s bytes\n' | sort >"$phase1/storage-files-before-stop.txt"
  du -sh "$root" >"$phase1/storage-disk-usage-before-stop.txt"
  snapshot_and_stop "$backend" "$port" "$phase1"
  echo PRIME_COMPLETE >"$phase1/status.txt"
  fi

  # Cold server process reopens the same namespace. Probe restores both prefixes.
  if [[ "$RESUME" == 1 && -f "$phase2/status.txt" ]]; then
    echo "RESUME_SKIP_POST_PRIME backend=$backend" >>"$OUT/intent.txt"
  else
    start_service "$backend" "$port" restore-cold "$phase2"
      if ! run_probe "$backend" "$port" restore "$phase2"; then
      if [[ ! -s "$phase2/probe.json" && -s "$phase2/client.log" ]]; then
        cp "$phase2/client.log" "$phase2/client-failure.log"
        rm -f "$phase2/client.log"
      fi
      exit 2
    fi
    snapshot_and_stop "$backend" "$port" "$phase2"
    echo COLD_RESTORE_COMPLETE >"$phase2/status.txt"
  fi

  # A third process reopens the same backend; OS page cache is now explicitly warm.
  start_service "$backend" "$port" restore-warm "$phase3"
  if ! run_probe "$backend" "$port" restore "$phase3"; then
    if [[ ! -s "$phase3/probe.json" && -s "$phase3/client.log" ]]; then
      cp "$phase3/client.log" "$phase3/client-failure.log"
      rm -f "$phase3/client.log"
    fi
    exit 2
  fi
  snapshot_and_stop "$backend" "$port" "$phase3"
  echo WARM_RESTORE_COMPLETE >"$phase3/status.txt"
  find "$root" -maxdepth 3 -type f -printf '%p %s bytes\n' | sort >"$phase3/storage-files-after-stop.txt"
  du -sh "$root" >"$phase3/storage-disk-usage.txt"
done

# Aggregate process snapshots by phase; retain raw rows and explicit L3 data vs WAL bytes.
"$VENV/bin/python" - "$OUT" <<'PY'
import glob,json,os,sys
from pathlib import Path
root=Path(sys.argv[1]); summaries={}
for backend in ('fast_file','extent'):
 summaries[backend]={}
 for phase in ('prime','restore-post-prime','restore-warm-repeat'):
  phase_dir=root/backend/phase
  files=sorted(set(glob.glob(str(phase_dir/'io'/'io-*.json'))+glob.glob(str(phase_dir/'io-*.json'))))
  snapshots=[]
  for path in files:
   try: data=json.load(open(path))
   except (OSError,json.JSONDecodeError): continue
   if data.get('signal') is None and any(s.get('pid')==data.get('pid') for s in snapshots): continue
   snapshots.append(data)
  ops={}
  # One exit snapshot per PID has the full totals; signal snapshots are interim.
  latest={}
  for snap in snapshots:
   pid=snap['pid']; old=latest.get(pid)
   if old is None or snap.get('timestamp_ns',0)>old.get('timestamp_ns',0): latest[pid]=snap
  for snap in latest.values():
   for name,bucket in snap.get('operations',{}).items():
    agg=ops.setdefault(name,{'calls':0,'requested_bytes':0,'returned_bytes':0})
    for key in agg: agg[key]+=bucket.get(key,0)
  probe=json.load(open(phase_dir/'probe.json'))
  summaries[backend][phase]={'probe':probe,'processes':list(latest.values()),'syscalls':ops}
(root/'paired-summary.json').write_text(json.dumps(summaries,indent=2)+'\n')
print(json.dumps({b:{p:{'backend':v['probe'].get('run_identity',{}).get('backend'),'target_latencies_s':[x.get('first_token_latency_s') for x in v['probe'].get('targets',[])],'syscalls':v['syscalls']} for p,v in phases.items()} for b,phases in summaries.items()},indent=2))
PY
printf 'storage_free_kb_after=%s\nstorage_free_inodes_after=%s\n' "$(df -Pk "$OUT" | awk 'NR==2 {print $4}')" "$(df -Pi "$OUT" | awk 'NR==2 {print $4}')" >>"$OUT/intent.txt"
printf 'DONE\n' >"$OUT/status.txt"
