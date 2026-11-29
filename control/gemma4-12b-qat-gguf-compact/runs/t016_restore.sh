#!/usr/bin/env bash
# T016 three-tier HiCache round trip for the 12B: prime the L3 extent tier in one
# process, then restore it in a second process with cold device and host tiers.
#
#   t016_restore.sh <out-dir>
#
# The 12B uses its own extent namespace (<out-dir>/l3-extent), separate from the
# E4B one. Evidence: the restore_disposition line, cached tokens, and the greedy
# text of both phases.
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-hicache
OUT=${1:?usage: t016_restore.sh <out-dir>}
RUNS=$ROOT/control/gemma4-12b-qat-gguf-compact/runs
PORT=${PORT:-31502}
export PORT
EXTENT=$OUT/l3-extent
mkdir -p "$OUT" "$EXTENT"
rm -f "$OUT"/*.json

serve() {  # $1 = dir, $2 = write policy, $3 = SWA pool floor ("" = default), rest = args
  local dir=$1 policy=$2 swa=$3
  shift 3
  local swa_env=()
  [[ -n $swa ]] && swa_env=(SGLANG_GEMMA4_SWA_POOL_TOKENS="$swa")
  mkdir -p "$dir"
  rm -f "$dir/hold"
  env "${swa_env[@]}" RUN12B_HOLD_FILE=$dir/hold \
    bash "$RUNS/run_12b.sh" "$dir/cell" \
      --context-length 32768 --max-running-requests 32 --mem-fraction-static 0.96 \
      --kv-cache-dtype fp8_e5m2 --attention-backend triton \
      --cuda-graph-backend-decode full --cuda-graph-max-bs-decode 32 \
      --disable-prefill-cuda-graph --chunked-prefill-size 4096 \
      --enable-hierarchical-cache --hicache-write-policy "$policy" "$@" \
      --hicache-io-backend kernel --hicache-mem-layout page_first \
      --hicache-host-memory-mode cache --hicache-storage-backend extent \
      --hicache-storage-prefetch-policy wait_complete \
      --hicache-storage-backend-extra-config "{\"storage_dir\": \"$EXTENT\", \"extent_size\": 67108864, \"file_size\": 34359738368, \"max_size\": 34359738368, \"min_free_space\": 1073741824}" \
      > "$dir/wrapper.log" 2>&1 &
  WRAP=$!
}

probe() {  # $1 = phase dir, $2 = phase
  local dir=$1 phase=$2
  for _ in $(seq 1 600); do
    grep -q '^READY' "$dir/cell/status.txt" 2>/dev/null && break
    kill -0 "$WRAP" 2>/dev/null || { echo "server exited early in $phase" >&2; return 1; }
    sleep 2
  done
  grep -q '^READY' "$dir/cell/status.txt" || { echo "NOT_READY $phase" >&2; touch "$dir/hold"; wait "$WRAP" || true; return 1; }
  T013_SERVER_LOG=$dir/cell/server.log PYTHONNOUSERSITE=1 /home/ubuntu/venvs/sglang-3090/bin/python \
    "$ROOT/control/gemma4-t013-opt-merge/runs/t013_restore_roundtrip.py" \
    "$PORT" q4_0 "$phase" "$dir" > "$dir/$phase.log" 2>&1 || echo "${phase}_PROBE_FAILED" >&2
  # Give the extent WAL a chance to checkpoint before the process goes away.
  sleep 20
  touch "$dir/hold"
  wait "$WRAP" || true
  ls -l "$EXTENT" | sed 's/  */ /g' > "$dir/extent-files.txt" 2>/dev/null || true
  grep -h 'disposition=RESTORE' "$dir/cell/server.log" | tail -2 > "$dir/restore-line.txt" 2>/dev/null || true
  grep -hE 'ExtentFileBackend|wal|l3wal|recover' "$dir/cell/server.log" > "$dir/extent-init.txt" 2>/dev/null || true
}

echo "== prime" >&2
# Small device/host pools in both phases: that is what forces every page of the
# prefix through the extent tier and makes its backup chain complete (a pool that
# simply holds the prefix leaves the chain pending, and the cold start then has
# nothing durable to restore). Same shape as the accepted E4B procedure.
serve "$OUT/prime" write_through 40960 --max-total-tokens 65536 --hicache-size 1
probe "$OUT/prime" prime
du -sh "$EXTENT" > "$OUT/extent-size.txt"

echo "== restore (cold device+host, same extent)" >&2
serve "$OUT/restore" write_back 40960 --max-total-tokens 65536 --hicache-size 1
probe "$OUT/restore" restore
du -sh "$EXTENT" >> "$OUT/extent-size.txt"

/home/ubuntu/venvs/sglang-3090/bin/python - "$OUT" <<'PY'
import json, os, sys
root = sys.argv[1]
prime = json.load(open(os.path.join(root, "prime", "prime.json")))
restore = json.load(open(os.path.join(root, "restore", "restore.json")))
line = ""
path = os.path.join(root, "restore", "restore-line.txt")
if os.path.exists(path):
    line = open(path).read().strip()
verdict = {
    "prime_cached": prime["main"]["cached_tokens"],
    "restore_cached": restore["main"]["cached_tokens"],
    "prime_prompt_tokens": prime["main"]["prompt_tokens"],
    "restore_prompt_tokens": restore["main"]["prompt_tokens"],
    "restore_short_greedy": restore["short_greedy"],
    "prime_short_greedy": prime["short_greedy"],
    "restore_line": line,
    "short_text_equal": prime["short_greedy"] == restore["short_greedy"],
}
verdict["restore_full"] = (
    "disposition=RESTORE" in line and "reason=full" in line
    and restore["main"]["cached_tokens"] >= restore["main"]["prompt_tokens"] - 2
)
verdict["verdict"] = "PASS" if (verdict["restore_full"] and verdict["short_text_equal"]) else "FAIL"
json.dump(verdict, open(os.path.join(root, "restore-verdict.json"), "w"), indent=1)
print(json.dumps(verdict, indent=1)[:1200])
PY
echo RESTORE_DONE
