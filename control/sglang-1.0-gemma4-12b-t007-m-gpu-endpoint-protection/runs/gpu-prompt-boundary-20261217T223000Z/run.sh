#!/usr/bin/env bash
set -u
run_dir=control/sglang-1.0-gemma4-12b-t007-m-gpu-endpoint-protection/runs/gpu-prompt-boundary-20261217T223000Z
server_pid=
cleanup() {
  if [[ -n "$server_pid" ]] && kill -0 "$server_pid" 2>/dev/null; then
    kill -TERM -- "-$server_pid" 2>/dev/null || true
    for _ in $(seq 1 30); do
      kill -0 "$server_pid" 2>/dev/null || break
      sleep 1
    done
    kill -KILL -- "-$server_pid" 2>/dev/null || true
    wait "$server_pid" 2>/dev/null || true
  fi
}
trap cleanup EXIT INT TERM
setsid bash "$run_dir/launch.sh" &
server_pid=$!
printf 'coordinator_pid=%s\nserver_group_pid=%s\nstart_utc=%s\n' "$$" "$server_pid" "$(date -u +%FT%TZ)" > "$run_dir/process.txt"
timeout --signal=TERM --kill-after=30s 7250s bash "$run_dir/client.sh"
client_status=$?
printf 'client_wrapper_exit=%s\nend_utc=%s\n' "$client_status" "$(date -u +%FT%TZ)" >> "$run_dir/process.txt"
exit "$client_status"
