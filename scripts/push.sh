#!/usr/bin/env bash
# Publish the committed work of this branch, in two steps, so that a yes always refers to a list that was shown:
#   scripts/push.sh         lists every commit that would be published and the plugins it touches, and prints a code
#   scripts/push.sh CODE    runs scripts/check.sh and pushes, if that list is still the same
# After a push to main it updates the plugins installed on this machine from this marketplace and compares versions:
# a release that is pushed but not installed is never loaded. Exit 4: pushed, but an installed copy is still old.
# A new minor version of lean-dev-flow (x.Y.0, not x.y.Z) goes out only when the delivery logs hold 3 rows of 類型 產品
# run on the version published before it (scripts/lean-dev-flow-maintain.md). The logs are listed one path per line in
# $AGENT_SKILLS_DELIVERY_LOGS, default ~/.config/agent-skills/delivery-logs, kept out of this repository. No list, a log
# that cannot be read or a log without the columns: stop. --first-baseline WHY lets one release through and keeps WHY
# in release-gate.log beside that list. Only once: when release-gate.log holds a line, --first-baseline is refused.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
baseline=
if [ "${1:-}" = --first-baseline ]; then
  [ -n "${2:-}" ] || { echo "--first-baseline needs a reason" >&2; exit 1; }
  baseline=$2; shift 2
fi
[ -z "$(git status --porcelain)" ] || { echo "uncommitted changes: commit them first" >&2; exit 1; }
branch=$(git symbolic-ref -q --short HEAD) || { echo "not on a branch" >&2; exit 1; }
git fetch -q origin
head=$(git rev-parse HEAD)
base=$(git rev-parse -q --verify "refs/remotes/origin/$branch" || git rev-parse origin/main)
commits=$(git rev-list "$base..$head")
[ -n "$commits" ] || { echo "nothing to push"; exit 0; }
code=$(printf '%s\n' "$branch" "$commits" | git hash-object --stdin | cut -c1-8)
logs=${AGENT_SKILLS_DELIVERY_LOGS:-${XDG_CONFIG_HOME:-$HOME/.config}/agent-skills/delivery-logs}
plugin=plugins/lean-dev-flow/.claude-plugin/plugin.json
gate=$(dirname "$logs")/release-gate.log
if [ -n "$baseline" ] && grep -q '[^[:space:]]' "$gate" 2>/dev/null; then
  echo "--first-baseline was used once already ($gate): it is for the first release only. Record 3 product deliveries, or ship a fix (x.y.Z)." >&2
  exit 1
fi
if [ -z "$baseline" ] && [ -f "$plugin" ]; then
  python3 -c '
import json, re, sys
new, old, logs = sys.argv[1:]
ver = lambda s: tuple(int(x) for x in re.findall(r"\d+", s)[:3])
new = ver(json.load(open(new, encoding="utf-8"))["version"])
if not old:
    sys.exit(0)                          # not published yet
old = ver(json.loads(old)["version"])
if new[2] != 0 or new[:2] == old[:2]:
    sys.exit(0)                          # a fix, or the same minor version
how = ("Make it: one path per line, each a docs/dev-flow-log.md of a project, e.g.\n  mkdir -p %s && echo /path/to/project/docs/dev-flow-log.md >> %s\n"
       "or for a first release without deliveries: scripts/push.sh --first-baseline WHY [CODE]") % (logs.rsplit("/", 1)[0], logs)
try:
    paths = [l.strip() for l in open(logs, encoding="utf-8") if l.strip()]
except OSError as e:
    sys.exit("lean-dev-flow %d.%d.0 needs 3 product deliveries on %d.%d, and the list of delivery logs cannot be read (%s).\n%s"
             % (new[0], new[1], old[0], old[1], e.strerror, how))
if not paths:
    sys.exit("%s lists no delivery log.\n%s" % (logs, how))
count = 0
for path in paths:
    try:
        text = open(path, encoding="utf-8").read()
    except OSError as e:
        sys.exit("%s (listed in %s) cannot be read: %s" % (path, logs, e.strerror))
    cols, found = None, False
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")] if line.strip().startswith("|") else None
        if cells is None:
            cols = None
        elif cols is None:
            cols = (cells.index("類型"), cells.index("外掛版本")) if "類型" in cells and "外掛版本" in cells else False
            found = found or bool(cols)
        elif cols and not re.fullmatch(r"[\s|:-]+", line) and len(cells) > max(cols):
            if cells[cols[0]] == "產品" and ver(cells[cols[1]])[:2] >= old[:2]:
                count += 1
    if not found:
        sys.exit("%s has no table with the columns 類型 and 外掛版本 (SKILL.md section 10)" % path)
if count < 3:
    sys.exit("lean-dev-flow %d.%d.0: %d product deliveries on %d.%d or later in the delivery logs, 3 are needed before a new minor "
             "version. Ship a fix as %d.%d.x instead, or wait for more deliveries." % (new[0], new[1], count, old[0], old[1], old[0], old[1]))
' "$plugin" "$(git show "$base:$plugin" 2>/dev/null || true)" "$logs" || exit 1
fi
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
if [ -n "$baseline" ]; then
  mkdir -p "$(dirname "$logs")"
  echo "$(date -u +%FT%TZ) ${head:0:12} $baseline" >> "$gate"
fi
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
echo "installed plugins match the repository; open sessions load them through the trigger of cck (README.md), else type /reload-plugins in each, or reopen it where Remote Control refuses that (/clear does not; lean-dev-flow hooks need nothing, unless hooks.json gained an event: then restart)"
