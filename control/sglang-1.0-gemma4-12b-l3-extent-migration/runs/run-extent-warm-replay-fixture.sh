#!/usr/bin/env bash
# Bounded replay of the exact paired-run Extent WAL as a fresh, copied fixture.
# Proves the corrected WAL replay serves the 4K/8K warm-restore query that the
# original third-process warm server clamped to one token. The source namespace
# is only read; the service runs on a sparse copy with repaired data dev/inode.
# Invoke under: timeout --signal=TERM --kill-after=60s 5400s <this-script> <out>.
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-1.0
VENV=/home/ubuntu/venvs/sglang-v1.0-m02
MODEL=/data/sglang-hicache/gemma4-12b/model
GGUF=$MODEL/gemma-4-12b-it-qat-q4_0.gguf
AOT=$ROOT/python/sglang/kernels/aot/python
LOCK=/tmp/f1-r16b-gpu-exclusive.lock
RUNS=$ROOT/control/sglang-1.0-gemma4-12b-l3-extent-migration/runs
SOURCE=$RUNS/paired-performance-20261211T073000Z/extent/storage
OUT=${1:?usage: run-extent-warm-replay-fixture.sh <new-output-dir>}
RESUME=${RESUME:-0}
[[ "$RESUME" == 0 || "$RESUME" == 1 ]] || { echo "INVALID_RESUME=$RESUME" >&2; exit 102; }
PORT=${PORT:-31678}
FULL_TOKENS=1146880
SWA_TOKENS=40960
SERVER_TIMEOUT=${SERVER_TIMEOUT:-3600}
CLIENT_TIMEOUT=${CLIENT_TIMEOUT:-1500}
WRAPPER_TIMEOUT=${WRAPPER_TIMEOUT:-5400}
MIN_STORAGE_FREE_KB=${MIN_STORAGE_FREE_KB:-4194304}
MIN_STORAGE_FREE_INODES=${MIN_STORAGE_FREE_INODES:-100000}
COMMON_OPS=/home/ubuntu/workspaces/3rdparty/.s3-build/sgl-kernel-v1m02-sm86-gguf/sm86/common_ops.so
AUX_OPS=$RUNS/kvcacheio-aux/build/lib/sglang_kvcacheio_aux.so
WRAPPER_PID=$$

[[ -r "$GGUF" && -r "$MODEL/config.json" && -r "$MODEL/tokenizer.json" ]] || { echo MODEL_ARTIFACT_MISSING >&2; exit 96; }
[[ -r "$COMMON_OPS" && -r "$AUX_OPS" ]] || { echo KERNEL_ARTIFACT_MISSING >&2; exit 97; }
[[ -d "$SOURCE" ]] || { echo SOURCE_NAMESPACE_MISSING >&2; exit 96; }
if [[ "$RESUME" == 0 ]]; then
  [[ ! -e "$OUT" ]] || { echo "OUTPUT_EXISTS $OUT" >&2; exit 94; }
  mkdir -p "$OUT/storage"
else
  [[ -d "$OUT/storage" && -f "$OUT/intent.txt" ]] || { echo "OUTPUT_NOT_RESUMABLE $OUT" >&2; exit 94; }
fi

if [[ "$RESUME" == 0 ]]; then
cat >"$OUT/intent.txt" <<EOF
purpose=replay the preserved paired-run Extent WAL on a copied fixture with the corrected replay, and prove the 4K/8K warm restore no longer clamps to one token
task=M04 T001
start=$(date -Is)
head=$(git -C "$ROOT" rev-parse HEAD)
branch=$(git -C "$ROOT" branch --show-current)
source_namespace=$SOURCE
source_sha256_manifest=$(sha256sum "$SOURCE"/hicache.meta_*.manifest | awk '{print $1}')
source_wal_sha256=$(cat "$SOURCE"/hicache.meta_*.wal.[0-9]* 2>/dev/null | sha256sum | awk '{print $1}')
fixture_copy=sparse copy; only the copied manifest data_dev/data_ino are repaired to the copy's inode
command="timeout --signal=TERM --kill-after=60s ${WRAPPER_TIMEOUT}s $(printf '%q ' "$0" "$OUT")"
wrapper_pid=$$
script=$0
script_sha256=$(sha256sum "$0" | awk '{print $1}')
lock=$LOCK
port=$PORT
model=$GGUF
model_sha256=$(sha256sum "$GGUF" | awk '{print $1}')
common_ops_sha256=$(sha256sum "$COMMON_OPS" | awk '{print $1}')
kvcacheio_aux_sha256=$(sha256sum "$AUX_OPS" | awk '{print $1}')
compute=frozen M02 Q4_0 GGUF + Humming + fused Q6_K head + FP8 E5M2 KV + CTA2 + full decode graph + chunked prefill 2048
cache_policy=write_through; backend=extent; layout=page_first_direct; prefetch=wait_complete; key_scheme=rank-suffix; extent_size=64M; file_size=8G
expected=one fresh service process opens the copied WAL; both 4K and 8K requests recover 4095/8191 cached tokens with matching greedy IDs and Host->Device load-back
cleanup=terminate and reap only this wrapper's service process group; verify port/GPU/lock; source namespace unmodified
EOF
else
  printf 'resume_started=%s\nresume_wrapper_pid=%s\nresume_script_sha256=%s\n' "$(date -Is)" "$$" "$(sha256sum "$0" | awk '{print $1}')" >>"$OUT/intent.txt"
fi

early_cleanup() { flock -u 9 2>/dev/null || true; }
trap early_cleanup EXIT

exec 9>"$LOCK"
flock -n 9 || { echo GPU_LOCK_BUSY >"$OUT/status.txt"; exit 90; }
if ss -ltn | grep -q ":$PORT\\b"; then echo "PORT_BUSY $PORT" >"$OUT/status.txt"; exit 91; fi
ps -eo pid,ppid,pgid,stat,etime,args >"$OUT/preflight-processes.txt"
ss -ltnp >"$OUT/preflight-listeners.txt" 2>&1 || true
nvidia-smi >"$OUT/preflight-nvidia-smi.txt" 2>&1 || true
ps -eo pid,ppid,pgid,stat,etime,args | grep -E 'sglang.launch_server|native-l3-probe.py|benchmark.one_batch' | grep -v grep >"$OUT/preexisting-workloads.txt" || true
[[ ! -s "$OUT/preexisting-workloads.txt" ]] || { echo ACTIVE_WORKLOAD_FOUND >"$OUT/status.txt"; exit 93; }
GPU_MIB=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | head -1 | tr -d ' ')
[[ "$GPU_MIB" =~ ^[0-9]+$ ]] && (( GPU_MIB <= 128 )) || { echo "GPU_NOT_IDLE memory_mib=$GPU_MIB" >"$OUT/status.txt"; exit 92; }
FREE_KB=$(df -Pk "$OUT" | awk 'NR==2 {print $4}')
FREE_INODES=$(df -Pi "$OUT" | awk 'NR==2 {print $4}')
[[ "$FREE_KB" =~ ^[0-9]+$ ]] && (( FREE_KB >= MIN_STORAGE_FREE_KB )) || { echo "STORAGE_FREE_SPACE_LOW available_kb=$FREE_KB required_kb=$MIN_STORAGE_FREE_KB" >"$OUT/status.txt"; exit 98; }
[[ "$FREE_INODES" =~ ^[0-9]+$ ]] && (( FREE_INODES >= MIN_STORAGE_FREE_INODES )) || { echo "STORAGE_FREE_INODES_LOW available=$FREE_INODES" >"$OUT/status.txt"; exit 99; }
MEM_AVAILABLE_KB=$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)
[[ "$MEM_AVAILABLE_KB" =~ ^[0-9]+$ ]] && (( MEM_AVAILABLE_KB >= 4194304 )) || { echo "HOST_MEMORY_AVAILABLE_LOW available_kb=$MEM_AVAILABLE_KB" >"$OUT/status.txt"; exit 101; }
printf 'storage_free_kb_before=%s\nstorage_free_inodes_before=%s\nhost_mem_available_kb_before=%s\n' "$FREE_KB" "$FREE_INODES" "$MEM_AVAILABLE_KB" >>"$OUT/intent.txt"
nvidia-smi --query-gpu=timestamp,name,memory.used,utilization.gpu --format=csv >"$OUT/gpu-before.csv"
awk '/MemTotal:|MemAvailable:|Shmem:|Mlocked:/{print}' /proc/meminfo >"$OUT/host-memory-before.txt"

# Copy the namespace without touching the source; only repair the data-file
# identity fields in the manifest copy so geometry validation accepts the copy.
if [[ "$RESUME" == 0 ]]; then
  cp -a --sparse=always "$SOURCE"/. "$OUT/storage/"
fi
SOURCE_FILES=$(find "$SOURCE" -maxdepth 1 -type f | wc -l)
COPY_FILES=$(find "$OUT/storage" -maxdepth 1 -type f | wc -l)
[[ "$SOURCE_FILES" == "$COPY_FILES" ]] || { echo FIXTURE_COPY_INCOMPLETE >"$OUT/status.txt"; exit 95; }
PYTHONPATH="$ROOT/python" PYTHONNOUSERSITE=1 "$VENV/bin/python" - "$OUT/storage" "$RUNS/native-l3-probe.py" "$OUT/preflight-replay.json" <<'PY'
import json, os, sys
from pathlib import Path
from transformers import AutoTokenizer
from sglang.srt.mem_cache.storage.extent.extent_metadata import (
    current_path, iter_segment_frames, read_current, read_manifest,
    replay_records, resolve_wal_range, segment_path, validate_geometry,
    SegmentFrames, write_manifest_atomic,
)
from sglang.srt.mem_cache.storage.extent.extent_file_backend import ExtentFileBackend
from sglang.srt.mem_cache.hicache_storage import PoolHitPolicy, PoolName, PoolTransfer
from sglang.srt.mem_cache.utils import get_storage_hash_str
from threading import RLock

root = Path(sys.argv[1])
manifest_path = next(root.glob("hicache.meta_*.manifest"))
suffix = manifest_path.name[len("hicache.meta") : -len(".manifest")]
data_path = root / f"hicache.data{suffix}"
state = read_manifest(manifest_path)
stat = os.stat(data_path)
state.data_dev, state.data_ino = stat.st_dev, stat.st_ino
write_manifest_atomic(manifest_path, state)
validate_geometry(state, extent_size=64000000, file_size=8000000000,
                  num_slots=125, data_dev=stat.st_dev, data_ino=stat.st_ino)
gen = read_current(current_path(root, suffix))
wr = resolve_wal_range(state, gen)
frames = []
for g in range(wr.start_generation, wr.end_generation + 1):
    frames += list(iter_segment_frames(segment_path(root, suffix, g), active=g == gen))
replay = replay_records([SegmentFrames(frames)], checkpoint_state=state, num_slots=state.num_slots)
tokenizer = AutoTokenizer.from_pretrained("/data/sglang-hicache/gemma4-12b/model", trust_remote_code=True)

class Index:
    def __init__(self, entries):
        self.index = {e.storage_key.decode(): e for e in entries}
    def lookup(self, key):
        return self.index.get(key)

backend = ExtentFileBackend.__new__(ExtentFileBackend)
backend._lock = RLock()
backend._allocator = Index(replay.entries)
backend.config_suffix = suffix
out = {"source": str(root), "manifest_checkpoint_lsn": state.checkpoint_lsn,
       "wal_generation": gen, "replayed_entries": len(replay.entries),
       "complete_groups": len(replay.complete_groups), "targets": {}}
for n, seed in ((4096, 1729 + 4096), (8192, 1729 + 8192)):
    span = len(tokenizer) - 2
    ids = [tokenizer.bos_token_id] + [((seed * 7919 + i * 104729) % span) + 1 for i in range(n - 1)]
    hashes = get_storage_hash_str(ids, page_size=1)
    transfer = PoolTransfer(name=PoolName.SWA, keys=["__placeholder__"] * 1024,
                            hit_policy=PoolHitPolicy.TRAILING_PAGES)
    result = backend.batch_exists_v2(hashes, [transfer])
    out["targets"][str(n)] = {
        "kv_hit_pages": result.kv_hit_pages,
        "swa_hit_pages": result.extra_pool_hit_pages.get(PoolName.SWA),
    }
json.dump(out, open(sys.argv[3], "w"), indent=2)
print(json.dumps(out, indent=2))
if any(v["kv_hit_pages"] < n - 1 for n, v in ((4096, out["targets"]["4096"]), (8192, out["targets"]["8192"]))):
    raise SystemExit("fixture replay still lacks the full pre-query frontier")
PY

export PYTHONNOUSERSITE=1 PYTHONPATH="$RUNS/io-probe:$RUNS/kvcacheio-aux/python:$AOT:$ROOT/python"
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
CUDA=$VENV/lib/python3.12/site-packages/nvidia/cu13
export LD_LIBRARY_PATH="$VENV/lib/python3.12/site-packages/tvm_ffi/lib:$VENV/lib/python3.12/site-packages/torch/lib:$CUDA/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export SGLANG_CACHE_DIR=/data/sglang-hicache/gemma4-12b/cache HF_HOME=/data/sglang-hicache/gemma4-12b/cache/hf-home
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_DATASETS_OFFLINE=1
export SGLANG_GGUF_HUMMING=1 SGLANG_GGUF_FUSED_Q6K_HEAD=1 SGLANG_HUMMING_DECODE_TUNING=cta2
export SGLANG_GEMMA4_SWA_POOL_TOKENS="$SWA_TOKENS" SGLANG_FA2_RAGGED_EXTEND=0
export SGLANG_UNIFIED_RADIX_TREE_CORE_BACKEND=rust SGLANG_RUST_BUILD_MODE=auto
export SGLANG_HICACHE_SKIP_HOST_DUPLICATE_RECLAIM=1
export SGLANG_L3_NATIVE_WRITE_PATH=0 SGLANG_KVCACHEIO_AUX_PATH="$AUX_OPS"
export SGLANG_KERNEL_COMMON_OPS_PATH="$COMMON_OPS"

ACTIVE_PID= LOCK_HELD=1
stop_service() {
  local spid=$1 dir=$2 rc=0
  set +e
  printf 'stop_requested=%s\nstop_target_pid=%s\n' "$(date -Is)" "$spid" >"$dir/stop.txt"
  ps -eo pid,ppid,pgid,stat,etime,args | awk -v pgid="$spid" 'NR == 1 || $3 == pgid {print}' >"$dir/processes-before-stop.txt"
  while read -r pid; do
    [[ "$pid" =~ ^[0-9]+$ ]] || continue
    kill -USR1 "$pid" 2>/dev/null || true
  done < <(ps -eo pid=,pgid=,args= | awk -v pgid="$spid" '$2 == pgid && ($3 ~ /python/ || $3 ~ /^sglang::/) {print $1}')
  sleep 2
  kill -TERM "$spid" 2>/dev/null
  local alive=1
  for _ in $(seq 1 90); do
    if ! kill -0 "$spid" 2>/dev/null; then alive=0; break; fi
    [[ "$(ps -o stat= -p "$spid" 2>/dev/null | tr -d ' ')" == Z* ]] && { alive=0; break; }
    sleep 1
  done
  if (( alive )); then
    printf 'group_term_escalation=%s\n' "$(date -Is)" >>"$dir/stop.txt"
    kill -TERM -- -"$spid" 2>/dev/null
    for _ in $(seq 1 15); do
      if ! kill -0 "$spid" 2>/dev/null; then alive=0; break; fi
      [[ "$(ps -o stat= -p "$spid" 2>/dev/null | tr -d ' ')" == Z* ]] && { alive=0; break; }
      sleep 1
    done
  fi
  if (( alive )); then
    printf 'group_kill_escalation=%s\n' "$(date -Is)" >>"$dir/stop.txt"
    kill -KILL -- -"$spid" 2>/dev/null
  fi
  wait "$spid" 2>/dev/null
  printf 'stop_reaped=%s\n' "$(date -Is)" >>"$dir/stop.txt"
  for _ in $(seq 1 30); do ss -ltn | grep -q ":$PORT\\b" || break; sleep 1; done
  ss -ltnp | grep ":$PORT\\b" >"$dir/port-after.txt" 2>&1
  [[ $? -ne 0 ]] || rc=1
  ps -eo pid,ppid,pgid,stat,etime,args | grep -F -- "--port $PORT" | grep -v grep >"$dir/processes-after.txt" 2>&1
  [[ ! -s "$dir/processes-after.txt" ]] || rc=1
  ACTIVE_PID=
  set -e
  return "$rc"
}
cleanup() {
  local rc=$? cleanup_rc=0
  trap - EXIT INT TERM
  set +e
  if [[ -n "$ACTIVE_PID" ]]; then stop_service "$ACTIVE_PID" "$OUT" || cleanup_rc=$?; fi
  nvidia-smi --query-gpu=timestamp,memory.used,utilization.gpu --format=csv >"$OUT/gpu-after.csv"
  awk '/MemTotal:|MemAvailable:|Shmem:|Mlocked:/{print}' /proc/meminfo >"$OUT/host-memory-after.txt"
  if (( LOCK_HELD )); then flock -u 9; LOCK_HELD=0; fi
  printf 'end=%s exit=%s cleanup_exit=%s\n' "$(date -Is)" "$rc" "$cleanup_rc" >>"$OUT/intent.txt"
  if (( rc == 0 && cleanup_rc != 0 )); then rc=$cleanup_rc; fi
  exit "$rc"
}
trap - EXIT
trap cleanup EXIT
trap 'exit 143' TERM
trap 'exit 130' INT

mkdir -p "$OUT/io"
export SGLANG_L3_IO_TRACE_DIR="$OUT/io" SGLANG_L3_IO_TRACE_ROOT="$OUT/storage"
args=(
  --model-path "$GGUF" --tokenizer-path "$MODEL" --served-model-name gemma4-12b
  --host 127.0.0.1 --port "$PORT" --tp-size 1 --device cuda
  --kv-cache-dtype fp8_e5m2 --attention-backend triton --mem-fraction-static .96
  --max-total-tokens "$FULL_TOKENS" --context-length 32768 --max-running-requests 32
  --swa-full-tokens-ratio .8 --cuda-graph-backend-decode full --cuda-graph-max-bs-decode 32
  --disable-prefill-cuda-graph --chunked-prefill-size 2048
  --trust-remote-code --load-format gguf --skip-server-warmup --enable-metrics --log-level info
  --enable-hierarchical-cache --hicache-write-policy write_through
  --hicache-io-backend direct --hicache-mem-layout page_first_direct
  --hicache-host-memory-mode cache
  --hicache-storage-backend extent --hicache-storage-key-scheme rank-suffix
  --hicache-storage-prefetch-policy wait_complete
  --hicache-storage-backend-extra-config "{\"storage_dir\":\"$OUT/storage\",\"extent_size\":\"64M\",\"file_size\":\"8G\",\"wal_checkpoint_seconds\":0}"
)
printf '%q ' "$VENV/bin/python" -m sglang.launch_server "${args[@]}" >"$OUT/launch-argv.txt"; echo >>"$OUT/launch-argv.txt"
printf 'port=%s\nstarted=%s\nwrapper_pid=%s\n' "$PORT" "$(date -Is)" "$$" >"$OUT/manifest.txt"
setsid /usr/bin/timeout --signal=TERM --kill-after=45s "$SERVER_TIMEOUT" "$VENV/bin/python" -m sglang.launch_server "${args[@]}" >"$OUT/server.log" 2>&1 &
ACTIVE_PID=$!
printf 'server_process_group=%s\n' "$ACTIVE_PID" >>"$OUT/manifest.txt"
ready=0
for _ in $(seq 1 900); do
  if curl -fsS --max-time 2 "http://127.0.0.1:$PORT/health_generate" >"$OUT/health.json" 2>/dev/null; then ready=1; break; fi
  kill -0 "$ACTIVE_PID" 2>/dev/null || break
  sleep 1
done
if (( ! ready )); then
  echo SERVER_READY_FAILED >"$OUT/status.txt"
  tail -160 "$OUT/server.log" >"$OUT/server-tail-on-failure.txt"
  exit 2
fi
curl -fsS --max-time 30 "http://127.0.0.1:$PORT/server_info" >"$OUT/server-info.json"
curl -fsS --max-time 30 "http://127.0.0.1:$PORT/metrics" >"$OUT/metrics-before.prom"
set +e
env -u SGLANG_L3_IO_TRACE_DIR -u SGLANG_L3_IO_TRACE_ROOT NATIVE_L3_BACKEND=extent \
  PYTHONPATH="$ROOT/python:$AOT" PYTHONNOUSERSITE=1 \
  /usr/bin/timeout --signal=TERM --kill-after=30s "$CLIENT_TIMEOUT" \
  "$VENV/bin/python" -u "$RUNS/native-l3-probe.py" "$PORT" restore "$OUT/probe.json" \
  >"$OUT/client.log" 2>&1
client_rc=$?
set -e
curl -fsS --max-time 30 "http://127.0.0.1:$PORT/metrics" >"$OUT/metrics-after.prom" || true
cleanup_stop_rc=0
stop_service "$ACTIVE_PID" "$OUT" || cleanup_stop_rc=$?
if (( client_rc != 0 )); then
  echo "WARM_REPLAY_PROBE_FAILED rc=$client_rc" >"$OUT/status.txt"
  exit 4
fi
if (( cleanup_stop_rc != 0 )); then
  echo "WARM_REPLAY_CLEANUP_FAILED rc=$cleanup_stop_rc" >"$OUT/status.txt"
  exit 5
fi

PYTHONPATH="$ROOT/python:$AOT" PYTHONNOUSERSITE=1 "$VENV/bin/python" - "$OUT" <<'PY'
import glob, json, re, sys
from pathlib import Path
out = Path(sys.argv[1])
probe = json.load(open(out / "probe.json"))
pre = json.load(open(out / "preflight-replay.json"))
targets = {}
functional = True
for item in probe.get("targets", []):
    n = item["target_tokens"]
    entry = {
        "input_sha256": item.get("input_sha256"),
        "cached_tokens": item.get("cached_tokens"),
        "storage_cached_tokens": item.get("storage_cached_tokens"),
        "host_cached_tokens": item.get("host_cached_tokens"),
        "device_cached_tokens": item.get("device_cached_tokens"),
        "prefetched_tokens": item.get("restore_prefetched_tokens"),
        "load_back_tokens": item.get("restore_load_back_tokens"),
        "output_ids": item.get("output_ids"),
        "first_token_latency_s": item.get("first_token_latency_s"),
    }
    entry["restored"] = (entry["cached_tokens"] or 0) >= n - 2
    entry["storage_hit_observed"] = bool(item.get("restore_storage_hit_observed"))
    entry["host_hit_observed"] = bool(item.get("restore_host_hit_observed"))
    entry["device_load_back_observed"] = bool(item.get("restore_device_load_back_observed"))
    entry["same_greedy_output"] = entry["output_ids"] == [236771]
    targets[str(n)] = entry
    functional = functional and entry["restored"] and entry["storage_hit_observed"] and entry["host_hit_observed"] and entry["device_load_back_observed"] and entry["same_greedy_output"]
preflight_ok = all(pre["targets"][n]["kv_hit_pages"] >= int(n) - 1 for n in ("4096", "8192"))
syscalls = {}
for path in glob.glob(str(out / "io" / "io-*.json")):
    try:
        data = json.load(open(path))
    except (OSError, ValueError):
        continue
    for name, bucket in data.get("operations", {}).items():
        agg = syscalls.setdefault(name, {"calls": 0, "requested_bytes": 0, "returned_bytes": 0})
        for key in agg:
            agg[key] += bucket.get(key, 0)
tracer_observed = any(k.startswith("data_file.") and v["calls"] > 0 for k, v in syscalls.items())
verdict = {
    "functional_pass": bool(functional and preflight_ok and len(targets) == 2),
    "preflight_replay_pass": preflight_ok,
    "targets": targets,
    "preflight": pre,
    "syscall_capture_observed": tracer_observed,
    "syscalls": syscalls,
    "probe_trigger_metrics": [t.get("restore_trigger", {}).get("async_restore_metrics_delta") for t in probe.get("targets", [])],
}
json.dump(verdict, open(out / "replay-verdict.json", "w"), indent=2)
print(json.dumps(verdict, indent=2))
raise SystemExit(0 if verdict["functional_pass"] else 2)
PY
printf 'storage_free_kb_after=%s\nstorage_free_inodes_after=%s\n' "$(df -Pk "$OUT" | awk 'NR==2 {print $4}')" "$(df -Pi "$OUT" | awk 'NR==2 {print $4}')" >>"$OUT/intent.txt"
printf 'DONE\n' >"$OUT/status.txt"
