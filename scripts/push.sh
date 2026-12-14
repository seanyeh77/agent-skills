#!/usr/bin/env bash
# Publish the committed work of this branch, in two steps, so that a yes always refers to a list that was shown:
#   scripts/push.sh         lists every commit that would be published and the plugins it touches, and prints a code
#   scripts/push.sh CODE    runs scripts/check.sh and pushes, if that list is still the same
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
[ -z "$(git status --porcelain)" ] || { echo "uncommitted changes: commit them first" >&2; exit 1; }
branch=$(git symbolic-ref -q --short HEAD) || { echo "not on a branch" >&2; exit 1; }
git fetch -q origin
head=$(git rev-parse HEAD)
base=$(git rev-parse -q --verify "refs/remotes/origin/$branch" || git rev-parse origin/main)
commits=$(git rev-list "$base..$head")
[ -n "$commits" ] || { echo "nothing to push"; exit 0; }
code=$(printf '%s\n' "$branch" "$commits" | git hash-object --stdin | cut -c1-8)
if [ $# = 0 ]; then
  echo "to origin/$branch, $(wc -l <<<"$commits" | tr -d ' ') commit(s):"
  for c in $commits; do
    touched=$(git diff-tree --no-commit-id --name-only -r -c --root "$c" | sed -E 's,^plugins/([^/]+)/.*,\1,; s,/.*,/,' | sort -u | paste -sd, -)
    echo "  $(git log -1 --format='%h %ad %s' --date=format:'%m-%d %H:%M' "$c")  [$touched]"
  done
  echo "Show the user this list. After a yes: scripts/push.sh $code"
  exit 3
fi
[ "$1" = "$code" ] || { echo "wrong code, or the commits changed since the list was shown: run scripts/push.sh and show the new list" >&2; exit 1; }
scripts/check.sh
git push origin "$head:refs/heads/$branch"
