#!/usr/bin/env bash
# Publish the committed work of this branch, in two steps, so that a yes always refers to a list that was shown:
#   scripts/push.sh         lists every commit that would be published and the plugins it touches, and prints a code
#   scripts/push.sh CODE    runs scripts/check.sh and pushes, if that list is still the same
# After a push to main it updates the plugins installed on this machine from this marketplace and compares versions:
# a release that is pushed but not installed is never loaded. Exit 4: pushed, but an installed copy is still old.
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

# The installed copy does not follow the repository by itself. The marketplace serves main only.
[ "$branch" = main ] && [ -f .claude-plugin/marketplace.json ] || exit 0
market=$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["name"])' .claude-plugin/marketplace.json)
manual="claude plugin marketplace update $market, then claude plugin update <plugin>@$market for each plugin above, then /reload-plugins in each open session"
# Installed plugins of this marketplace whose version differs from this repository: "name installed wanted" per line.
stale(){ claude plugin list --json | python3 -c '
import json, pathlib, sys
market, have = sys.argv[1], json.load(sys.stdin)
for f in sorted(pathlib.Path("plugins").glob("*/.claude-plugin/plugin.json")):
    want = json.loads(f.read_text(encoding="utf-8"))
    for p in have:
        if p.get("id") == "%s@%s" % (want["name"], market) and p.get("version") != want["version"]:
            print(want["name"], p.get("version"), want["version"])' "$market"; }
command -v claude >/dev/null || { echo "pushed; no claude command here, so update the installed plugins by hand: $manual" >&2; exit 4; }
claude plugin marketplace update "$market" >/dev/null 2>&1 || { echo "pushed; claude plugin marketplace update $market failed: $manual" >&2; exit 4; }
old=$(stale) || { echo "pushed; claude plugin list --json failed: $manual" >&2; exit 4; }
while read -r name _; do
  [ -n "$name" ] && { claude plugin update "$name@$market" </dev/null >/dev/null 2>&1 || true; }
done <<<"$old"
old=$(stale) || { echo "pushed; claude plugin list --json failed: $manual" >&2; exit 4; }
if [ -n "$old" ]; then
  while read -r name have want; do echo "installed $name is $have, the repository has $want" >&2; done <<<"$old"
  echo "update by hand: $manual" >&2
  exit 4
fi
echo "installed plugins match the repository; type /reload-plugins in each open session to load them (/clear does not; lean-dev-flow hooks need nothing, unless hooks.json gained an event: then restart)"
