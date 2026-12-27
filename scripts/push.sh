#!/usr/bin/env bash
# Publish the committed work of this branch, in two steps, so that what goes out is always a list that was looked at:
#   scripts/push.sh         lists every commit that would be published and the plugins it touches, and prints a code
#   scripts/push.sh CODE    runs scripts/check.sh (unless lane.sh merge just did) and pushes, if that list is still the same
# After a push to main it updates the plugins installed on this machine from this marketplace and compares versions:
# a release that is pushed but not installed is never loaded. Exit 4: pushed, but an installed copy is still old.
# A new minor version of lean-dev-flow (x.Y.0, not x.y.Z) goes out after it did one piece of product work itself: a row of
# 類型 產品 with exactly that 外掛版本 in a delivery log (scripts/lean-dev-flow-maintain.md). The rows are printed with the
# list, for the user to judge. The logs are listed one path per line in $AGENT_SKILLS_DELIVERY_LOGS, default
# ~/.config/agent-skills/delivery-logs, kept out of this repository. Without such a row: --because WHY, in both steps. WHY is
# printed with the list, is part of the code, and is kept in release-gate.log beside that file.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
because=
if [ "${1:-}" = --because ]; then
  [[ ${2:-} == *[![:space:]]* ]] || { echo "--because needs a reason" >&2; exit 1; }
  because=$2; shift 2
fi
[ -z "$(git status --porcelain)" ] || { echo "uncommitted changes: commit them first" >&2; exit 1; }
branch=$(git symbolic-ref -q --short HEAD) || { echo "not on a branch" >&2; exit 1; }
git fetch -q origin
head=$(git rev-parse HEAD)
base=$(git rev-parse -q --verify "refs/remotes/origin/$branch" || git rev-parse origin/main)
commits=$(git rev-list "$base..$head")
[ -n "$commits" ] || { echo "nothing to push"; exit 0; }
# Nobody but the agent looks at the list, so a program looks for secrets in every one of these commits, also in what a later one
# removed again. It is the scan that lean-dev-flow gives to projects; without it nothing is pushed.
python3 -IB -c '
import importlib.util, sys
spec = importlib.util.spec_from_file_location("push", sys.argv[1]); push = importlib.util.module_from_spec(spec); spec.loader.exec_module(push)
found = ["%s: %s" % (c[:10], what) for c in sys.argv[2:] for what in push.look(c)]
if found: sys.exit("looks like a secret, not pushed:\n  " + "\n  ".join(found[:10]) + "\nRewrite these commits: removing it in a new one is not enough")
' plugins/lean-dev-flow/skills/lean-dev-flow/templates/scripts/push.py $commits || exit 1
# An installed plugin only updates when its version changes. Asked here and not in check.sh, which also runs for each piece of
# work on its way into main, where the version is not raised yet.
for p in plugins/*/; do
  f=${p}.claude-plugin/plugin.json
  git diff --quiet origin/main HEAD -- "$p" && continue
  v=$(git show "origin/main:$f" 2>/dev/null | grep '"version"') || continue          # a new plugin
  [ "$v" != "$(grep '"version"' "$f")" ] || { echo "$p changed but its version did not: raise \"version\" in $f and commit" >&2; exit 1; }
done
code=$(printf '%s\n' "$branch" "$commits" "$because" | git hash-object --stdin | cut -c1-8)
logs=${AGENT_SKILLS_DELIVERY_LOGS:-${XDG_CONFIG_HOME:-$HOME/.config}/agent-skills/delivery-logs}
plugin=plugins/lean-dev-flow/.claude-plugin/plugin.json
rows=
if [ -z "$because" ] && [ -f "$plugin" ]; then
  rows=$(python3 -c '
import json, sys
new, old, logs = sys.argv[1:]
new = json.load(open(new, encoding="utf-8"))["version"]
old = json.loads(old)["version"] if old else new          # not published yet: nothing to compare with
if not new.endswith(".0") or new.split(".")[:2] == old.split(".")[:2]:
    sys.exit(0)                                           # a fix, or the same minor version
rows = []
try:
    for path in filter(None, map(str.strip, open(logs, encoding="utf-8"))):
        cols = None
        for line in open(path, encoding="utf-8"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")] if line.startswith("|") else []
            if "類型" in cells and "外掛版本" in cells:
                cols = cells.index("類型"), cells.index("外掛版本")
            elif not cells:
                cols = None
            elif cols and len(cells) > max(cols) and (cells[cols[0]], cells[cols[1]]) == ("產品", new):
                rows.append("  " + " | ".join(cells)[:300])
except OSError as e:
    sys.exit("a delivery log cannot be read: %s" % e)
if not rows:
    sys.exit("lean-dev-flow %s has no 產品 row of its own version in the logs listed in %s. Do one piece of product work with it "
             "(claude --plugin-dir plugins/lean-dev-flow) and add the row, or: scripts/push.sh --because WHY" % (new, logs))
print("\n".join(rows))' "$plugin" "$(git show "$base:$plugin" 2>/dev/null || true)" "$logs") || exit 1
fi
if [ $# = 0 ]; then
  echo "to origin/$branch, $(wc -l <<<"$commits" | tr -d ' ') commit(s):"
  for c in $commits; do
    touched=$(git diff-tree --no-commit-id --name-only -r -c --root "$c" | sed -E 's,^plugins/([^/]+)/.*,\1,; s,/.*,/,' | sort -u | paste -sd, -)
    echo "  $(git log -1 --format='%h %ad %s' --date=format:'%m-%d %H:%M' "$c")  [$touched]"
  done
  [ -z "$rows" ] || printf 'product work done with this version:\n%s\n' "$rows"
  [ -z "$because" ] || echo "released without product work done with it, because: $because"
  echo "Look through this list: only the work meant to go out, nothing private (what it changes: git diff ${base:0:12} ${head:0:12}). Then: scripts/push.sh $([ -z "$because" ] || printf -- '--because %q ' "$because")$code"
  exit 3
fi
[ "$1" = "$code" ] || { echo "wrong code, or the commits changed since the list was shown: run scripts/push.sh and show the new list" >&2; exit 1; }
# lane.sh merge ran scripts/check.sh on these files a moment ago: not again. Only when dev.json says that this was its check,
# within the last hour, and when the same files never failed in the log it keeps. Anything unclear: run it.
passed=
if git show "$head:dev.json" 2>/dev/null | grep -qxF '{"check": "bash scripts/check.sh"}' && lanes=$(cat "$(git rev-parse --git-common-dir)/lean-dev-flow-lanes" 2>/dev/null); then
  passed=$(awk -v tree="$(git rev-parse "$head^{tree}")" -v now="$(date +%s)" '$1 == tree && $2 == "failed" { bad = 1 }
    $1 == tree && $2 == "passed" && $3 <= now && $3 > now - 3600 { ago = int((now - $3) / 60) " min" } END { if (!bad) print ago }' "$lanes/checked.log" 2>/dev/null) || passed=
fi
if [ -n "$passed" ]; then echo "scripts/check.sh passed on exactly these files $passed ago (lane.sh merge): not run again"; else scripts/check.sh; fi
AGENT_SKILLS_PUSH=1 git push origin "$head:refs/heads/$branch"   # .githooks/pre-push refuses a push to main without it
if [ -n "$because" ]; then
  mkdir -p "$(dirname "$logs")"
  echo "$(date -u +%FT%TZ) ${head:0:12} ${because//$'\n'/ }" >> "$(dirname "$logs")/release-gate.log"
fi

# The installed copy does not follow the repository by itself. The marketplace serves main only.
[ "$branch" = main ] && [ -f .claude-plugin/marketplace.json ] || exit 0
market=$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["name"])' .claude-plugin/marketplace.json)
manual="claude plugin marketplace update $market, then claude plugin update <plugin>@$market for each plugin above, then reopen each open session"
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
# cck (README.md) restarts open sessions by itself; say only what is left to do, so that nobody is sent to type /reload-plugins
# over Remote Control, which refuses it.
if grep -qs "cck trigger" "${XDG_CONFIG_HOME:-$HOME/.config}"/systemd/user/*.path; then
  echo "installed plugins match the repository. Nothing to do: cck restarts each open session once it has been idle for a while"
else
  echo "installed plugins match the repository. Reopen each open session to load them (/clear is not enough; in a local terminal /reload-plugins also works, over Remote Control it does not)"
fi
