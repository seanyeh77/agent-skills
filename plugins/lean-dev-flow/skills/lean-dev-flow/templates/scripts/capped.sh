#!/bin/sh
# scripts/capped.sh COMMAND...: runs it with a limit on memory and without swap; over the limit only something that runs in here is killed.
# The limit is "memory" in dev.json: "6G", "800M", or a share of this computer's memory; "50%" without it. It holds for all that runs through
# this at the same time on this computer, in any project. When they differ the last one started sets it: a lower one can kill what runs already.
# Containers are not in it: docker run --memory. D-Bus is off in here: Chromium asks systemd through it for a scope outside the limit. Where the user has no systemd (a Mac, a container, CI) it says so and runs without a limit.
set -eu; [ $# -gt 0 ] || { echo "usage: scripts/capped.sh COMMAND..." >&2; exit 2; }
slice=${CAPPED_SLICE:-devcapped.slice} # for tests. No "-" in the name: it would be a slice inside another
case $(cat /proc/self/cgroup 2>/dev/null) in */"$slice"/*) exec "$@" ;; esac # in it already
max=$(sed -nE 's/.*"memory"[[:space:]]*:[[:space:]]*("[^"]*"|[^,} ]*).*/\1/p' "$(dirname "$0")/../dev.json" 2>/dev/null | head -n 1)
[ -n "$max" ] || max='"50%"'
# Checked here: systemd also takes "8" (bytes), and all that runs in the slice would be killed.
if ! printf %s "$max" | grep -qE '^"([1-9][0-9]?%|[1-9][0-9]*G|[1-9][0-9]+M)"$'; then
  echo "capped.sh: \"memory\" in dev.json is $max, not like \"6G\", \"800M\" or \"50%\": using 50%" >&2
  max='"50%"'
fi
max=${max#\"} run="systemd-run --user --scope -q --slice=$slice"
# Without "continue" systemd ends all of the scope with a TERM, which does not look like a lack of memory. Not known for a scope before systemd 253.
$run -p OOMPolicy=continue -- true 2>/dev/null && run="$run -p OOMPolicy=continue"
# Tried first: after exec nobody could tell a systemd-run that failed from a command that failed. The slice must really have a limit.
if systemctl --user set-property --runtime "$slice" MemoryMax="${max%\"}" MemorySwapMax=0 2>/dev/null &&
  $run -- choom -n 1000 -- sh -c 'grep -q "[0-9]" "/sys/fs/cgroup$(cut -d: -f3 /proc/self/cgroup)/../memory.max"' >/dev/null 2>&1; then
  exec $run -- choom -n 1000 -- env DBUS_SESSION_BUS_ADDRESS=disabled: "$@"
fi
echo "capped.sh: no limit on memory: no systemd of the user that can set one here" >&2
exec "$@"
