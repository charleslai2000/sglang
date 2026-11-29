#!/usr/bin/env bash
# T017 L3 root-cause probe: same two-process restore procedure under two SWA
# device-pool floors, with the HiCache capacity ledger enabled in both phases.
#
#   t017_l3_probe.sh <out-dir> [swa-floor] [hicache-size]
#
# The only difference between the passing and the failing configurations is the
# SWA floor, so any ledger difference is causal.
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-hicache
RUNS=$ROOT/control/gemma4-12b-qat-gguf-compact/runs
OUT=${1:?usage: t017_l3_probe.sh <out-dir> [swa-floor] [hicache-size]}
FLOOR=${2:-40960}
HCSIZE=${3:-1}
PORT=${PORT:-31512}
export PORT FLOOR HCSIZE
EXTENT=$OUT/l3-extent
LEDGER=$OUT/ledger.jsonl
mkdir -p "$OUT" "$EXTENT"
rm -f "$OUT"/*.json "$LEDGER"

serve() {  # $1 = dir, $2 = policy
  local dir=$1 policy=$2
  mkdir -p "$dir"
  rm -f "$dir/hold"
  env SGLANG_GEMMA4_SWA_POOL_TOKENS="$FLOOR" \
      SGLANG_HICACHE_LEDGER="$dir/ledger.jsonl" \
      RUN12B_HOLD_FILE=$dir/hold \
    bash "$RUNS/run_12b.sh" "$dir/cell" \
      --context-length 32768 --max-running-requests 32 --mem-fraction-static .96 \
      --max-total-tokens 65536 --hicache-size "$HCSIZE" \
      --kv-cache-dtype fp8_e5m2 --attention-backend triton \
      --disable-prefill-cuda-graph --chunked-prefill-size 4096 \
      --enable-hierarchical-cache --hicache-write-policy "$policy" \
      --hicache-io-backend kernel --hicache-mem-layout page_first \
      --hicache-host-memory-mode cache --hicache-storage-backend extent \
      --hicache-storage-prefetch-policy wait_complete \
      --hicache-storage-backend-extra-config "{\"storage_dir\": \"$EXTENT\", \"extent_size\": 67108864, \"file_size\": 4294967296, \"max_size\": 4294967296, \"min_free_space\": 1073741824}" \
      > "$dir/wrapper.log" 2>&1 &
  WRAP=$!
}

probe() {  # $1 = dir, $2 = phase
  local dir=$1 phase=$2
  local ready=0
  for _ in $(seq 1 300); do
    if grep -q '^READY' "$dir/cell/status.txt" 2>/dev/null; then ready=1; break; fi
    grep -q 'READY_FAILED' "$dir/cell/status.txt" 2>/dev/null && break
    kill -0 "$WRAP" 2>/dev/null || break
    sleep 2
  done
  if [[ $ready -ne 1 ]]; then
    echo "${phase}_SERVER_NOT_READY" >&2
    tail -5 "$dir/cell/server.log" 2>/dev/null | sed 's/^/  | /' >&2
    touch "$dir/hold"; wait "$WRAP" || true
    cat "$dir/ledger.jsonl" >> "$LEDGER" 2>/dev/null || true
    return 1
  fi
  if [[ ${CLIENT:-t013} == t016 ]]; then
    # The T016 client: three identical passes over a T013_TARGET_TOKENS prefix,
    # first pass after a restarted server is the restore test.
    T013_SERVER_LOG=$dir/cell/server.log T013_TARGET_TOKENS=${TARGET_TOKENS:-4130} \
      PYTHONNOUSERSITE=1 timeout 600 \
      /home/ubuntu/venvs/sglang-3090/bin/python \
      "$RUNS/t016_l3_probe.py" "$PORT" "$dir/$phase.json" \
      > "$dir/$phase.log" 2>&1 || echo "${phase}_PROBE_FAILED" >&2
  else
    T013_SERVER_LOG=$dir/cell/server.log \
      T013_TARGET_TOKENS=${TARGET_TOKENS:-20000} PYTHONNOUSERSITE=1 \
      timeout 600 /home/ubuntu/venvs/sglang-3090/bin/python \
      "$ROOT/control/gemma4-t013-opt-merge/runs/t013_restore_roundtrip.py" \
      "$PORT" q4_0 "$phase" "$dir" > "$dir/$phase.log" 2>&1 || echo "${phase}_PROBE_FAILED" >&2
  fi
  # Give the extent WAL a chance to checkpoint before the process goes away
  # (T016's accepted procedure used 20 s; shorter waits lose the tail).
  sleep "${SETTLE_S:-20}"
  ls -l "$EXTENT" | sed 's/  */ /g' > "$dir/extent-files.txt" 2>/dev/null || true
  grep -hE 'ExtentFileBackend|wal|l3wal|recover|extent_index' "$dir/cell/server.log" \
    > "$dir/extent-init.txt" 2>/dev/null || true
  touch "$dir/hold"
  wait "$WRAP" || true
  cat "$dir/ledger.jsonl" >> "$LEDGER" 2>/dev/null || true
}

echo "== floor=$FLOOR hicache=$HCSIZE prime" >&2
serve "$OUT/prime" write_through
probe "$OUT/prime" prime || { echo "PRIME_FAILED" >&2; exit 1; }
echo "== floor=$FLOOR hicache=$HCSIZE restore" >&2
serve "$OUT/restore" write_back
probe "$OUT/restore" restore

python3 - "$OUT" <<'PY'
import json, os, sys
root = sys.argv[1]
summary = {"floor": os.environ.get("FLOOR"), "verdict": None}
for phase in ("prime", "restore"):
    path = os.path.join(root, phase, f"{phase}.json")
    if os.path.exists(path):
        data = json.load(open(path))
        if "main" in data:
            summary[phase] = {
                "prompt_tokens": data["main"].get("prompt_tokens"),
                "cached_tokens": data["main"].get("cached_tokens"),
                "log": data.get("log"),
            }
        else:  # t016 client: passes list
            passes = data.get("passes") or []
            summary[phase] = {
                "passes": [
                    {"prompt": p.get("prompt_tokens"), "cached": p.get("cached_tokens")}
                    for p in passes
                ],
                "prompt_tokens": passes[-1].get("prompt_tokens") if passes else None,
                "cached_tokens": passes[0].get("cached_tokens") if passes else None,
                "log": data.get("log"),
            }
prev = summary.get("restore", {})
summary["verdict"] = (
    "PASS"
    if prev.get("cached_tokens") and prev.get("prompt_tokens")
    and prev["cached_tokens"] >= prev["prompt_tokens"] - 2
    else "FAIL"
)
ledger = os.path.join(root, "ledger.jsonl")
counts = {}
drops = []
judgments = []
prechecks = []
allocfails = []
if os.path.exists(ledger):
    for line in open(ledger):
        rec = json.loads(line)
        counts[rec["evt"]] = counts.get(rec["evt"], 0) + 1
        if rec["evt"] in ("backup_dropped",):
            drops.append(rec)
        elif rec["evt"] == "no_material_judgment":
            judgments.append(rec)
        elif rec["evt"] == "backup_precheck":
            prechecks.append(rec)
        elif rec["evt"] == "host_alloc_failed":
            allocfails.append(rec)
summary["ledger_counts"] = counts
summary["drops"] = drops[:6]
summary["judgments"] = judgments[-2:]
summary["host_alloc_failed"] = allocfails[:4]
# Aggregate the drop reasons: this is the capacity ledger the task asked for.
agg = {}
for rec in drops:
    key = rec.get("reason", "?")
    bucket = agg.setdefault(key, {"n": 0, "requested_tokens": 0,
                                  "host_available_tokens": 0,
                                  "writeback_floor_tokens": 0})
    bucket["n"] += 1
    for field in ("requested_tokens", "host_available_tokens",
                  "writeback_floor_tokens"):
        value = rec.get(field)
        if isinstance(value, (int, float)):
            bucket[field] = max(bucket[field], int(value))
summary["drop_reasons"] = agg
if prechecks:
    last = prechecks[-1]
    summary["precheck_last"] = last
json.dump(summary, open(os.path.join(root, "summary.json"), "w"), indent=1)
print(json.dumps(summary, indent=1)[:3000])
PY
echo PROBE_DONE
