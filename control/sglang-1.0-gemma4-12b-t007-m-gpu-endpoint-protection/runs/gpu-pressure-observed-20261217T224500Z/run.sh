#!/usr/bin/env bash
set -u
run_dir=control/sglang-1.0-gemma4-12b-t007-m-gpu-endpoint-protection/runs/gpu-pressure-observed-20261217T224500Z
launch_pid=
timeout_pid=
cleanup_server() {
  if [[ -f "$run_dir/server-timeout.pid" ]]; then
    timeout_pid=$(cat "$run_dir/server-timeout.pid")
  fi
  if [[ -n "$timeout_pid" ]] && kill -0 "$timeout_pid" 2>/dev/null; then
    kill -TERM -- "-$timeout_pid" 2>/dev/null || true
    for _ in $(seq 1 45); do
      kill -0 "$timeout_pid" 2>/dev/null || break
      sleep 1
    done
    kill -KILL -- "-$timeout_pid" 2>/dev/null || true
  fi
  if [[ -n "$launch_pid" ]]; then
    wait "$launch_pid" 2>/dev/null || true
  fi
}
trap cleanup_server EXIT INT TERM
bash "$run_dir/launch.sh" &
launch_pid=$!
printf 'coordinator_pid=%s\nlaunch_pid=%s\nstart_utc=%s\n' "$$" "$launch_pid" "$(date -u +%FT%TZ)" > "$run_dir/process.txt"
timeout --signal=TERM --kill-after=30s 7250s bash "$run_dir/client.sh"
client_status=$?
printf 'client_wrapper_exit=%s\nend_utc=%s\n' "$client_status" "$(date -u +%FT%TZ)" >> "$run_dir/process.txt"
cleanup_server
trap - EXIT INT TERM
exit "$client_status"
