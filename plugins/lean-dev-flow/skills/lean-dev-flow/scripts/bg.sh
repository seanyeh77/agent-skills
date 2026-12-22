#!/usr/bin/env bash
# A long command for an agent that has nothing else to do until it ends: start it, then wait for the
# end itself instead of guessing a time or watching a log for a word.
#   bg.sh run NAME COMMAND...   starts COMMAND detached, output in the folder below as NAME.log; prints that path
#   bg.sh wait NAME [SECONDS]   returns as soon as it has ended, or after SECONDS (default 110: a foreground call ends at
#                               120; at most 240: after 5 minutes without a call an agent pays for its whole context again).
#                               Prints the last lines, the lines that look like failures, and "ended rc=N" or "still
#                               running". Exit status: the command's; 75 while it still runs
# Files are in ${BG_DIR:-${TMPDIR:-/tmp}/bg}.
set -uo pipefail
die(){ echo "bg.sh: $*" >&2; exit 2; }
dir=${BG_DIR:-${TMPDIR:-/tmp}/bg}
[[ ${2:-} =~ ^[A-Za-z0-9][A-Za-z0-9_.-]*$ ]] || die "usage: bg.sh run NAME COMMAND... | bg.sh wait NAME [SECONDS]"
name=$2; f=$dir/$name
case $1 in
run)
  shift 2; [ $# -gt 0 ] || die "no command"
  mkdir -p "$dir"
  [ ! -e "$f.pid" ] || [ -e "$f.rc" ] || ! kill -0 "$(cat "$f.pid")" 2>/dev/null || die "$name is still running: bg.sh wait $name, or another name"
  rm -f "$f.rc"
  # set -m: without it bash starts a & command with SIGINT ignored. The status is written however it ends; rename so that a reader never sees a half-written file.
  set -m; nohup bash -c 'f=$1; shift; "$@"; echo $? > "$f.rc.tmp"; mv "$f.rc.tmp" "$f.rc"' _ "$f" "$@" > "$f.log" 2>&1 < /dev/null &
  echo $! > "$f.pid"
  echo "$f.log" ;;
wait)
  [ -e "$f.pid" ] || die "no $name: bg.sh run $name COMMAND..."
  s=${3:-110}; end=$((SECONDS + (s > 240 ? 240 : s)))
  while [ ! -e "$f.rc" ] && kill -0 "$(cat "$f.pid")" 2>/dev/null && [ "$SECONDS" -lt "$end" ]; do sleep 1; done
  [ -e "$f.rc" ] || kill -0 "$(cat "$f.pid")" 2>/dev/null || sleep 1     # ended this second: the status file follows
  tail -n 12 "$f.log" | cut -c1-300
  grep -nE '(^|[^A-Za-z])(FAIL|FAILED|Traceback|fatal:|error:)' "$f.log" | tail -n 8 | cut -c1-300
  if [ -e "$f.rc" ]; then rc=$(cat "$f.rc"); echo "ended rc=$rc ($f.log)"; exit "$rc"
  elif kill -0 "$(cat "$f.pid")" 2>/dev/null; then echo "still running ($f.log): bg.sh wait $name again"; exit 75
  else echo "ended without a status: it was killed ($f.log)"; exit 1; fi ;;
*) die "usage: bg.sh run NAME COMMAND... | bg.sh wait NAME [SECONDS]" ;;
esac
