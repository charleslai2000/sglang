#!/usr/bin/env bash
# T019.2 diagnostic: prime an exact prefix, then cold-restore it across processes.
# This keeps the production Full/SWA device targets and uses a bounded 8 GiB L2.
set -Eeuo pipefail
ROOT=/home/ubuntu/workspaces/3rdparty/sglang-hicache
RUNS=$ROOT/control/gemma4-12b-qat-gguf-compact/runs
OUT=${1:?usage: run-r3.sh <durable-output-dir>}
RESUME_PRIME=${RESUME_PRIME:-0}
PORT=${PORT:-31512}
FLOOR=40960
HCSIZE=${HCSIZE:-8}
TARGET=${TARGET_TOKENS:-10306}
# r3l: the L3 write pipeline runs far behind the last request (each 1,023-key SWA
# extent write took 10-16 s), so a fixed quiesce sleep tore the service down with
# 4 of 5 chunk groups persisted.  Poll the published manifest instead.
DRAIN_TIMEOUT=${DRAIN_TIMEOUT:-900}
DRAIN_POLL=${DRAIN_POLL:-5}
DRAIN_STABLE=${DRAIN_STABLE:-3}
WAL_CKPT_SECONDS=${WAL_CKPT_SECONDS:-10}
TAIL_PROBE=${TAIL_PROBE:-1}
PRIME_PASSES=${PRIME_PASSES:-3}
EXTENT=$OUT/l3-extent
LEDGER=$OUT/ledger.jsonl
PYTHON=/home/ubuntu/venvs/sglang-3090/bin/python
AOT=/data/sglang-hicache/g2-quasar-runs/20261110T-g2-postrope-e5m2-quality/aot-sm86-package
LOCK=/tmp/f1-r16b-gpu-exclusive.lock
mkdir -p "$OUT"
if [[ $RESUME_PRIME != 1 && -e "$EXTENT" ]] && find "$EXTENT" -mindepth 1 -print -quit | grep -q .; then
  echo "refusing non-empty extent directory: $EXTENT" >&2
  exit 2
fi
if [[ $RESUME_PRIME != 1 ]]; then
  mkdir -p "$EXTENT"
fi
export PORT FLOOR HCSIZE TARGET
WRAP=
HOLD_FILE=
cleanup_owned_server() {
  local rc=$?
  trap - EXIT INT TERM
  if [[ -n $WRAP ]] && kill -0 "$WRAP" 2>/dev/null; then
    [[ -z $HOLD_FILE ]] || touch "$HOLD_FILE"
    wait "$WRAP" || true
  fi
  exit "$rc"
}
trap cleanup_owned_server EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

serve() { # dir, policy
  local dir=$1 policy=$2
  if [[ -n $WRAP ]]; then
    echo "previous service wrapper still owned: $WRAP" >&2
    return 1
  fi
  mkdir -p "$dir"
  rm -f "$dir/hold"
  HOLD_FILE="$dir/hold"
  # run_12b.sh owns the GPU lock for this entire service lifecycle.
  local -a cache_args=(
    --context-length 32768 --max-running-requests 32 --mem-fraction-static .96
    --max-total-tokens 1146880
    --kv-cache-dtype fp8_e5m2 --attention-backend triton
    --disable-prefill-cuda-graph --chunked-prefill-size 2048
    --cuda-graph-max-bs-decode 32
    --enable-hierarchical-cache --hicache-write-policy "$policy"
    --hicache-io-backend kernel --hicache-mem-layout page_first
    --hicache-host-memory-mode cache --hicache-storage-backend extent
    --hicache-storage-prefetch-policy wait_complete
    --hicache-storage-backend-extra-config
    "{\"storage_dir\": \"$EXTENT\", \"extent_size\": 67108864, \"file_size\": 4294967296, \"max_size\": 4294967296, \"min_free_space\": 1073741824}"
  )
  cache_args+=(--hicache-size "$HCSIZE")
  env SGLANG_GEMMA4_SWA_POOL_TOKENS="$FLOOR" \
      SGLANG_GGUF_HUMMING="${SGLANG_GGUF_HUMMING:-0}" \
      SGLANG_HICACHE_EXTENT_BACKEND_WAL_CHECKPOINT_SECONDS="$WAL_CKPT_SECONDS" \
      SGLANG_HICACHE_LEDGER="$dir/ledger.jsonl" \
      RUN12B_HOLD_FILE="$dir/hold" \
    PORT="$PORT" bash "$RUNS/run_12b.sh" "$dir/cell" "${cache_args[@]}" \
      >"$dir/wrapper.log" 2>&1 &
  WRAP=$!
}

# Wait until the durable manifest covers the exact prompt AND every submitted
# D->H backup has produced an L3 submission, stable across several checkpoint
# ticks.  Skipping this is what made r3l look like a coverage bug: the manifest
# contained exactly the writes that had completed, and the process was killed
# with the fifth chunk group still in flight.
drain_l3() { # dir
  local dir=$1
  local log="$dir/cell/server.log" ledger="$dir/ledger.jsonl"
  local prechecks submissions last="" stable=0 deadline=$((SECONDS + DRAIN_TIMEOUT))
  local t0=$SECONDS cov="$dir/l3-coverage.json"
  prechecks=$(grep -c '"evt": "backup_precheck"' "$ledger" 2>/dev/null | tr -d ' ' || true)
  if [[ -z $prechecks || $prechecks == 0 ]]; then
    echo "DRAIN_NO_BACKUP_PRECHECK ledger=$ledger" >&2
    return 1
  fi
  while (( SECONDS < deadline )); do
    submissions=$(grep -c 'evt=restore_backup' "$log" 2>/dev/null | tr -d ' ' || true)
    submissions=${submissions:-0}
    # The published manifest is the authority: it can be complete while the
    # last few D->H submissions are still being reconciled (stale skips,
    # deferred persists).  Requiring submissions == prechecks as well would
    # turn a legitimate skip into a false drain timeout.
    if PYTHONPATH="$ROOT/python:$AOT" PYTHONNOUSERSITE=1 "$PYTHON" \
         "$RUNS/t0192/l3_coverage.py" --extent "$EXTENT" --target "$TARGET" \
         --probe "$RUNS/t016_l3_probe.py" --out "$cov" >"$dir/l3-coverage.log" 2>&1; then
      if [[ $submissions == "$last" ]]; then stable=$((stable + 1)); else stable=0; last=$submissions; fi
      if (( stable >= DRAIN_STABLE )); then
        printf 'drain_seconds=%s\nbackup_prechecks=%s\nl3_submissions=%s\nsubmissions_complete=%s\nstable_polls=%s\nwal_checkpoint_seconds=%s\n' \
          "$((SECONDS - t0))" "$prechecks" "$submissions" \
          "$([[ $submissions -ge $prechecks ]] && echo 1 || echo 0)" "$stable" "$WAL_CKPT_SECONDS" \
          >"$dir/l3-drain.txt"
        cat "$dir/l3-drain.txt"
        return 0
      fi
    else
      stable=0
      last=""
    fi
    sleep "$DRAIN_POLL"
  done
  printf 'drain_timeout_seconds=%s\nbackup_prechecks=%s\nlast_l3_submissions=%s\nwal_checkpoint_seconds=%s\n' \
    "$((SECONDS - t0))" "$prechecks" "${submissions:-0}" "$WAL_CKPT_SECONDS" >"$dir/l3-drain.txt"
  echo "DRAIN_TIMEOUT $(cat "$dir/l3-drain.txt" | tr '\n' ' ')" >&2
  tail -5 "$dir/l3-coverage.log" >&2 2>/dev/null || true
  return 1
}

probe() { # dir, phase
  local dir=$1 phase=$2 ready=0
  for _ in $(seq 1 300); do
    if grep -q '^READY' "$dir/cell/status.txt" 2>/dev/null; then ready=1; break; fi
    grep -q 'READY_FAILED' "$dir/cell/status.txt" 2>/dev/null && break
    kill -0 "$WRAP" 2>/dev/null || break
    sleep 2
  done
  if [[ $ready != 1 ]]; then
    echo "${phase}_SERVER_NOT_READY" >&2
    tail -20 "$dir/cell/server.log" >&2 || true
    touch "$dir/hold"; wait "$WRAP" || true
    cat "$dir/ledger.jsonl" >>"$LEDGER" 2>/dev/null || true
    return 1
  fi
  local full_tokens swa_tokens
  full_tokens=$(grep 'Full KV Cache is allocated' "$dir/cell/server.log" | tail -1 | grep -oE '#tokens: [0-9]+' | awk '{print $2}')
  swa_tokens=$(grep 'SWA KV Cache is allocated' "$dir/cell/server.log" | tail -1 | grep -oE '#tokens: [0-9]+' | awk '{print $2}')
  if [[ $full_tokens != 1146880 || -z $swa_tokens || $swa_tokens -lt $FLOOR || $swa_tokens -gt $((FLOOR + 64)) ]]; then
    echo "${phase}_POOL_MISMATCH full=${full_tokens:-missing} expected=1146880 swa=${swa_tokens:-missing} floor=$FLOOR tolerance=64" >&2
    touch "$dir/hold"; wait "$WRAP" || true
    cat "$dir/ledger.jsonl" >>"$LEDGER" 2>/dev/null || true
    return 1
  fi
  printf 'full_device_tokens=%s\nswa_device_tokens=%s\n' "$full_tokens" "$swa_tokens" >"$dir/device-pool.txt"
  local probe_timeout=1500
  [[ $phase != restore ]] || probe_timeout=2400
  T013_SERVER_LOG="$dir/cell/server.log" T013_TARGET_TOKENS="$TARGET" \
    T013_TAIL_PROBE="${TAIL_PROBE:-1}" \
    T013_PRIME_PASSES="$PRIME_PASSES" \
    T013_MISS_PROBE="$([[ $phase == restore ]] && echo 1 || echo 0)" \
    T013_SEED_UNKNOWN_HASH="$([[ $phase == restore ]] && echo 1 || echo 0)" \
    T013_PROBE_PHASE="$phase" T013_MISS_INDEX="2" \
    PYTHONPATH="$ROOT/python:$AOT" PYTHONNOUSERSITE=1 timeout "$probe_timeout" "$PYTHON" \
    "$RUNS/t016_l3_probe.py" "$PORT" "$dir/$phase.json" \
    >"$dir/$phase.log" 2>&1 || {
      cat "$dir/$phase.log" >&2
      touch "$dir/hold"; wait "$WRAP" || true
      return 1
    }
  cp "$dir/$phase.json" "$dir/probe-raw.json"
  if [[ $phase == prime ]]; then
    drain_l3 "$dir" || { touch "$dir/hold"; wait "$WRAP" || true; WRAP=; HOLD_FILE=; cat "$dir/ledger.jsonl" >>"$LEDGER" 2>/dev/null || true; return 1; }
  fi
  ls -l "$EXTENT" | sed 's/  */ /g' >"$dir/extent-files.txt" 2>/dev/null || true
  touch "$dir/hold"
  wait "$WRAP" || true
  WRAP=
  HOLD_FILE=
  cat "$dir/ledger.jsonl" >>"$LEDGER" 2>/dev/null || true
  if [[ $phase == restore ]]; then
    analyze_restore "$dir"
  else
    analyze_prime "$dir"
  fi
}

analyze_prime() {
  local dir=$1
  T016_PROBE_PATH="$RUNS/t016_l3_probe.py" \
    T013_PROBE_RAW="$dir/probe-raw.json" T013_TARGET_TOKENS="$TARGET" \
    PYTHONNOUSERSITE=1 PYTHONPATH="$ROOT/python:$AOT" "$PYTHON" - "$OUT" <<'PY'
import hashlib, json, os, sys
from array import array
from sglang.srt.mem_cache.utils import compute_node_hash_values
from sglang.srt.mem_cache.storage.extent.extent_metadata import read_manifest
out=sys.argv[1]
raw=json.load(open(os.environ['T013_PROBE_RAW']))
entries=os.path.join(out,'prime','l3-extent')
if not os.path.isdir(entries): entries=os.path.join(out,'l3-extent')
manifest_path=next((os.path.join(entries,n) for n in os.listdir(entries) if n.endswith('.manifest')),None)
if manifest_path is None: raise RuntimeError(f'prime manifest missing under {entries}')
manifest=read_manifest(manifest_path)
keys={e.storage_key.decode('utf-8') for e in manifest.entries}
probe_path=os.environ['T016_PROBE_PATH']
import importlib.util
spec=importlib.util.spec_from_file_location('t016_l3_probe',probe_path); probe=importlib.util.module_from_spec(spec); spec.loader.exec_module(probe)
ids=probe.exact_prompt_tokens(int(os.environ['T013_TARGET_TOKENS']))
class N:
 def __init__(self,key,parent=None,hashes=None): self.key=key; self.parent=parent; self.hash_value=hashes
root=N(array('q'),hashes=[]); child=N(array('q',ids),root); hashes=compute_node_hash_values(child,1)
full=next((e.storage_key.decode('utf-8')[64:] for e in manifest.entries if e.component==0),None)
if full is None: raise RuntimeError('prime manifest has no Full entries')
full_keys=[h+full for h in hashes]; swa_keys=[h+'.swa'+full for h in hashes]; start=max(0,len(ids)-1024)
summary={'manifest_path':manifest_path,'checkpoint_lsn':manifest.checkpoint_lsn,'entries':len(manifest.entries),'target_tokens':len(ids),'prompt_sha256':raw.get('prompt_ids_sha256'),'continuation_sha256':raw.get('continuation_ids_sha256'),'full_keys':len(full_keys),'full_hits':sum(k in keys for k in full_keys),'swa_window_keys':len(swa_keys[start:]),'swa_window_hits':sum(k in keys for k in swa_keys[start:]),'prime':raw}
summary['pass']=summary['full_hits']==summary['full_keys'] and summary['swa_window_hits']==summary['swa_window_keys'] and summary['full_keys']>0 and summary['swa_window_keys']>0
json.dump(summary,open(os.path.join(out,'prime','prime-summary.json'),'w'),indent=2)
print(json.dumps({k:v for k,v in summary.items() if k!='prime'},indent=2))
if not summary['pass']: raise SystemExit(2)
PY
}

analyze_restore() {
  local dir=$1
  T016_PROBE_PATH="$RUNS/t016_l3_probe.py" \
    T013_PROBE_RAW="$dir/probe-raw.json" T013_SERVER_LOG_COPY="$dir/cell/server.log" \
    T013_EXPECTED_MANIFEST="$EXTENT" T013_TARGET_TOKENS="$TARGET" \
    PYTHONNOUSERSITE=1 PYTHONPATH="$ROOT/python:$AOT" "$PYTHON" - "$OUT" <<'PY'
import importlib.util, json, os, sys
from array import array
from sglang.srt.mem_cache.storage.extent.extent_metadata import read_manifest
from sglang.srt.mem_cache.utils import compute_node_hash_values
out=sys.argv[1]
probe_path=os.environ['T016_PROBE_PATH']
spec=importlib.util.spec_from_file_location('t016_l3_probe', probe_path)
probe=importlib.util.module_from_spec(spec); spec.loader.exec_module(probe)
prime=json.load(open(os.path.join(out,'prime','probe-raw.json')))
restore=json.load(open(os.environ['T013_PROBE_RAW']))
manifest_path=next(os.path.join(os.environ['T013_EXPECTED_MANIFEST'],n) for n in os.listdir(os.environ['T013_EXPECTED_MANIFEST']) if n.endswith('.manifest'))
manifest=read_manifest(manifest_path)
entries=manifest.entries
entry_keys={e.storage_key.decode('utf-8') for e in entries}
full_entries=[e for e in entries if e.component==0]
suffix=next(e.storage_key.decode('utf-8')[64:] for e in full_entries)
ids=probe.exact_prompt_tokens(int(os.environ['T013_TARGET_TOKENS']))
class HashNode:
 def __init__(self,key,parent=None,hashes=None): self.key=key; self.parent=parent; self.hash_value=hashes
root_node=HashNode(array('q'),hashes=[])
child=HashNode(array('q',ids),root_node)
hashes=compute_node_hash_values(child,1)
full_keys=[h+suffix for h in hashes]
swa_keys=[h+'.swa'+suffix for h in hashes]
window_start=max(0,len(ids)-1024)
full_hits=sum(k in entry_keys for k in full_keys)
swa_hits=sum(k in entry_keys for k in swa_keys[window_start:])
miss=restore.get('genuine_miss_probe') or {}
import re as _re
def _prefix_pass(passes):
    # 'prefix-<digits>' only: the localisation pass is labelled 'prefix-tail'.
    cands=[x for x in passes if _re.fullmatch(r'prefix-\d+', str(x.get('label','')))]
    if not cands: raise RuntimeError('no prefix pass recorded')
    return cands[-1]
# Compare a prime pass with the same cached length when one exists (the warm
# repeats); a single-pass prime arm has none, and the continuation pass then
# carries the greedy-parity signal.
rp=_prefix_pass(restore['passes'])
pp=next((x for x in prime['passes'] if _re.fullmatch(r'prefix-\d+', str(x.get('label',''))) and x.get('cached_tokens')==rp.get('cached_tokens')), None)
_greedy_ref='same-cached-prefix' if pp is not None else 'continuation'
pc=next(x for x in prime['passes'] if x.get('label')=='continuation')
rc=next(x for x in restore['passes'] if x.get('label')=='continuation')
def vals(x): return [v for v in (x or []) if v is not None]
a=vals(pc.get('input_logprobs')); b=vals(rc.get('input_logprobs'))
top_a=pc.get('input_top_logprobs') or []; top_b=rc.get('input_top_logprobs') or []
# Localisation probe: score the last 64 PROMPT positions as well, so a restore
# divergence can be attributed to the region that owns it (Full chunk boundary
# vs the final sliding window) instead of only being visible 1-token-later.
def _tail(passes):
    return next((x for x in passes if x.get('label')=='prefix-tail'), None)
tp,tr=_tail(prime['passes']),_tail(restore['passes'])
tail={'available':tp is not None and tr is not None}
if tail['available']:
    ta=[v for v in (tp.get('input_logprobs') or []) if v is not None]
    tb=[v for v in (tr.get('input_logprobs') or []) if v is not None]
    def _lp(row):
        return float(row[0]) if isinstance(row,(list,tuple)) and row and row[0] is not None else None
    pa=[_lp(r) for r in ta]; pb=[_lp(r) for r in tb]
    diffs=[(i,x,y) for i,(x,y) in enumerate(zip(pa,pb)) if x is not None and y is not None and x!=y]
    target=int(os.environ.get('T013_TARGET_TOKENS','10306'))
    tail.update({
        'scored_positions_prime':len(ta),'scored_positions_restore':len(tb),
        'logprobs_equal':ta==tb and len(ta)>=50 and len(ta)==len(tb),
        'top5_equal':(tp.get('input_top_logprobs')==tr.get('input_top_logprobs') and len(tp.get('input_top_logprobs') or [])>=50),
        'token_ids_equal':[r[1] for r in ta if isinstance(r,(list,tuple)) and len(r)>1]==[r[1] for r in tb if isinstance(r,(list,tuple)) and len(r)>1],
        'differing_positions':len(diffs),
        'first_differing_prompt_index':(target-len(ta)+diffs[0][0]) if diffs else None,
        'max_abs_diff':max((abs(x-y) for _,x,y in diffs),default=0.0),
        'per_position_abs_diff':[None if (x is None or y is None) else round(abs(x-y),9) for x,y in zip(pa,pb)],
    })
correct={'scored_positions_prime':len(a),'scored_positions_restore':len(b),'continuation_logprobs_equal':a==b and len(a)>=50 and len(a)==len(b),'continuation_top5_equal':top_a==top_b and len(top_a)>=50 and len(top_a)==len(top_b),'greedy_ids_equal':(pp.get('output_ids')==rp.get('output_ids')) if pp is not None else (pc.get('output_ids')==rc.get('output_ids')),'greedy_reference':_greedy_ref,'prefix_tail':tail}
log=open(os.environ['T013_SERVER_LOG_COPY'],errors='ignore').read()
# The seed anchor deliberately changes a token inside its own span, so the seed
# request MUST miss.  r3l's gate demanded seed_cached_tokens >= anchor-2, which
# only holds for a known-hash seed and made the lifecycle un-passable.
miss_ok=(miss.get('status')==200 and miss.get('probe_order')=='before_exact_restore'
         and miss.get('changed_token_index')==2
         and miss.get('prompt_tokens',0)>=int(os.environ.get('T013_TARGET_TOKENS','10306'))-1
         and miss.get('seed_status')==200 and miss.get('unknown_anchor_tokens',0)>=64
         and miss.get('seed_prompt_tokens',0)==miss.get('unknown_anchor_tokens')
         and miss.get('seed_cached_tokens',0)<=miss.get('changed_token_index',2)+1
         and miss.get('cached_tokens',0)<=miss.get('unknown_anchor_tokens',0)+2
         and miss.get('prefetch_issued',0)>0 and miss.get('prefetch_revoked',0)>0
         and miss.get('storage_miss',0)>0 and miss.get('restore_recompute',0)>0)
_common={'same_exact_prompt':prime.get('prompt_ids_sha256')==restore.get('prompt_ids_sha256'),'same_continuation':prime.get('continuation_ids_sha256')==restore.get('continuation_ids_sha256'),'production_full_pool':all(int(open(os.path.join(out,arm,'device-pool.txt')).read().split('=',1)[1].splitlines()[0])==1146880 for arm in ('prime','restore')),'manifest_full_keys_complete':full_hits==len(full_keys) and len(full_keys)>0,'manifest_swa_window_complete':swa_hits==len(swa_keys[window_start:]) and swa_hits>0,'cold_full_cached':rp.get('prompt_tokens')==len(ids) and rp.get('cached_tokens',0)>=len(ids)-2,'l3_query_reads_finalize':log.count('evt=prefetch_issued')>0 and log.count('evt=extent_read')>0 and 'prefetch_io_finished' in log and 'prefetch_finalize' in log,'continuation_logprobs_equal':correct['continuation_logprobs_equal'],'continuation_top5_equal':correct['continuation_top5_equal'],'greedy_ids_equal':correct['greedy_ids_equal'],'genuine_miss_recomputed':miss_ok}
verdict=dict(_common)
if tail['available']:
    verdict['prefix_tail_logprobs_equal']=tail['logprobs_equal']
    verdict['prefix_tail_top5_equal']=tail['top5_equal']
summary={'prompt_sha256':prime.get('prompt_ids_sha256'),'prime':prime,'restore':restore,'manifest':{'path':manifest_path,'bytes':os.path.getsize(manifest_path),'checkpoint_lsn':manifest.checkpoint_lsn,'entries':len(entries),'full_keys':len(full_keys),'full_hits':full_hits,'swa_window_keys':len(swa_keys[window_start:]),'swa_window_hits':swa_hits},'correctness':correct,'verdict':verdict}
summary['verdict']['pass']=all(verdict.values())
json.dump(summary,open(os.path.join(out,'summary.json'),'w'),indent=2)
print(json.dumps(summary['verdict'],indent=2))
if not summary['verdict']['pass']: raise SystemExit(2)
PY
}

echo "intent start=$(date -Is) out=$OUT port=$PORT floor=$FLOOR full_target=1146880 gguf_humming=${SGLANG_GGUF_HUMMING:-0} hicache_gb=$HCSIZE target_tokens=$TARGET policy=prime:write_through,restore:write_back drain_timeout=$DRAIN_TIMEOUT wal_ckpt=$WAL_CKPT_SECONDS"
printf 'start=%s\nout=%s\nport=%s\nfloor=%s\nfull_device_target=1146880\ngguf_humming=%s\nhicache_gb=%s\ntarget_tokens=%s\nprime_policy=write_through\nrestore_policy=write_back\nprime_passes=%s\ndrain_timeout=%s\ndrain_poll=%s\ndrain_stable=%s\nwal_checkpoint_seconds=%s\n' \
  "$(date -Is)" "$OUT" "$PORT" "$FLOOR" "${SGLANG_GGUF_HUMMING:-0}" "$HCSIZE" "$TARGET" "$PRIME_PASSES" \
  "$DRAIN_TIMEOUT" "$DRAIN_POLL" "$DRAIN_STABLE" "$WAL_CKPT_SECONDS" >"$OUT/intent.txt"
{
  printf 'source_head=%s\n' "$(git -C "$ROOT" rev-parse HEAD)"
  git -C "$ROOT" status --short
  git -C "$ROOT" diff --binary
  git -C "$ROOT" diff --binary --no-index /dev/null "$0" || [[ $? == 1 ]]
} | sha256sum | awk '{print "source_worktree_sha256=" $1}' >>"$OUT/intent.txt"
: >"$LEDGER"
# Re-analyze an existing run without touching the GPU (used when only the
# analyzer changed).
if [[ ${ANALYZE_ONLY:-0} == 1 ]]; then
  analyze_prime "$OUT/prime" || true
  analyze_restore "$OUT/restore"
  exit $?
fi
# Prime the exact target at the frozen 40,960 SWA floor; the prefix and its
# tokenized continuation are identical across the two service processes.
if [[ $RESUME_PRIME == 1 ]]; then
  if [[ ! -s "$OUT/prime/probe-raw.json" || ! -s "$OUT/prime/device-pool.txt" ]]; then
    echo "resume requested without a completed prime result" >&2
    exit 2
  fi
  echo "prime resume requires validated full+SWA coverage; use only after a PASS prime-summary" >&2
  if [[ ! -s "$OUT/prime/prime-summary.json" ]] || ! grep -q '"pass": true' "$OUT/prime/prime-summary.json"; then
    exit 2
  fi
  analyze_prime "$OUT/prime"
else
  serve "$OUT/prime" write_through
  probe "$OUT/prime" prime
fi
# A second cold process at the SAME frozen pools reopens the exact prime Extent.
# The restore analyzer runs before any request and checks the existing manifest.
serve "$OUT/restore" write_back
probe "$OUT/restore" restore
du -sh "$EXTENT" >"$OUT/extent-size.txt"
