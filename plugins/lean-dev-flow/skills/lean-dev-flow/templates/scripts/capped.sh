#!/bin/sh
# scripts/capped.sh COMMAND...: runs it with a limit on memory and without swap; over the limit only something that runs in here is killed.
# The limit is "memory" in dev.json: "6G", or a share of this computer's memory; "50%" without it. It holds for all that runs through this
# at the same time on this computer, in any project; when they differ, the last one started sets it. Containers are not in it: docker run --memory.
# Where the user has no systemd (a Mac, a container, CI) it says so and runs the command without a limit.
set -eu
[ $# -gt 0 ] || { echo "usage: scripts/capped.sh COMMAND..." >&2; exit 2; }
slice=${CAPPED_SLICE:-devcapped.slice} # for tests. No "-" in the name: it would be a slice inside another
case $(cat /proc/self/cgroup 2>/dev/null) in */"$slice"/*) exec "$@" ;; esac # in it already
max=$(sed -n 's/.*"memory": *"\([^"]*\)".*/\1/p' "$(dirname "$0")/../dev.json" 2>/dev/null | head -n 1)
# Tried with "true" first: after exec nobody could tell a systemd-run that failed from a command that failed.
if systemctl --user set-property --runtime "$slice" MemoryMax="${max:=50%}" MemorySwapMax=0 2>/dev/null &&
  systemd-run --user --scope -q --slice="$slice" -- choom -n 1000 -- true >/dev/null 2>&1; then
  # Without D-Bus: Chromium asks systemd through it for a scope of its own, which is outside the limit.
  exec systemd-run --user --scope -q --slice="$slice" -- choom -n 1000 -- env DBUS_SESSION_BUS_ADDRESS=disabled: "$@"
fi
echo "capped.sh: no limit on memory: no systemd of the user here, or it does not take \"memory\": \"$max\" (dev.json)" >&2
exec "$@"
