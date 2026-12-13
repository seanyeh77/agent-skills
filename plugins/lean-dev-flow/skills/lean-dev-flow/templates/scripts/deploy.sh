#!/usr/bin/env bash
# Deploy what is committed, and go back to the version before it if the new one does not work.
#
# Fill in the functions. Each runs in its own shell with "set -e": it ends at the first command that fails, and
# variables do not last beyond it. With the second deploy, try the way back while nobody uses the service:
# SMOKE=false scripts/deploy.sh must end with the old version running.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

version_now(){ todo; }      # print what runs now, asked from the service itself; print nothing if nothing runs yet
version_new(){ todo; }      # print what version_now will print after this deploy, e.g. git rev-parse --short HEAD
build(){ todo; }            # build the new version; what runs is not touched
check_new(){ todo; }        # real work through the new version beside the running one (container with --memory, no network)
wait_idle(){ todo; }        # wait until no work is in progress, with a limit
backup(){ todo; }           # back up the data and check that the backup can be read; readable by the owner only
start_new(){ todo; }
start_old(){ todo; }        # the old version must be able to read data the new one wrote
healthy(){ todo; }          # wait until it answers, with a limit
smoke(){ todo; }            # one real, short job through the live service; removes its own data whatever happens
clean_old(){ todo; }        # delete versions older than the previous one

step(){ printf '\n==> %s\n' "$1"; }
die(){ echo "$1" >&2; exit 1; }
# Sets RC, OUT for get. Never call these in an "if", "&&" or "||": bash then ignores "set -e" in everything below.
try(){ set +e; ( set -e; "$@" ); RC=$?; set -e; }
get(){ set +e; OUT=$(set -e; "$@"); RC=$?; set -e; }
must(){ step "$1"; shift; try "$@"; if [ "$RC" != 0 ]; then die "failed: $*"; fi; }
tree(){ git rev-parse HEAD; git status --porcelain --untracked-files=normal; }

if missing=$(grep -oE '^[a-z_]+\(\)\{ todo;' "${BASH_SOURCE[0]}"); then
  die "fill in first: $(sed 's/().*//' <<<"$missing" | tr '\n' ' ')"
fi
[ -z "$(git status --porcelain --untracked-files=normal)" ] || die "uncommitted changes: commit them first, so the running version can be found again"
TREE=$(tree)
get version_now; OLD=$OUT; if [ "$RC" != 0 ]; then die "version_now failed"; fi
get version_new; NEW=$OUT; if [ "$RC" != 0 ] || [ -z "$NEW" ]; then die "version_new failed"; fi
[ "$NEW" != "$OLD" ] || die "$NEW is already running; without a new version number nobody can tell the two apart"

started=0 works=0
back(){
  trap - EXIT; trap '' HUP INT QUIT TERM
  if [ "$works" = 1 ]; then exit 0; fi
  if [ "$started" = 0 ]; then echo "FAILED before the service was touched." >&2; exit 1; fi
  if [ -z "$OLD" ]; then echo "FAILED, and there is no earlier version to go back to." >&2; exit 1; fi
  step "Going back to $OLD"
  try start_old; a=$RC; try healthy; b=$RC; get version_now
  if [ "$a$b$RC" = 000 ] && [ "$OUT" = "$OLD" ]; then echo "FAILED. $OLD is running again." >&2
  else echo "FAILED, and $OLD did not come back either: the service needs a look NOW." >&2; fi
  exit 1
}
trap back EXIT
trap 'exit 130' HUP INT QUIT TERM

must "Tests"                                 python3 scripts/run_tests.py --if-needed
must "Build"                                 build
must "Real work through the new version"     check_new
must "Waiting until nothing is in progress"  wait_idle
must "Backup"                                backup
[ "$(tree)" = "$TREE" ] || die "files changed during the deploy: start again"
started=1
must "Switching"                             start_new
must "Is it healthy?"                        healthy
get version_now; [ "$OUT" = "$NEW" ] || die "running: ${OUT:-nothing}, expected: $NEW"
must "One real job"                          ${SMOKE:-smoke}
works=1
step "Deleting old versions"; try clean_old; [ "$RC" = 0 ] || echo "could not delete old versions; the new one is fine"
echo "Deployed $NEW in $SECONDS s (before: ${OLD:-nothing})."
