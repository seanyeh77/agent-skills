#!/usr/bin/env bash
# Everything that must hold before a push. scripts/push.sh runs it.
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.." || exit 1
bad=0
fail(){ echo "FAIL $1" >&2; bad=1; }

claude plugin validate . >/dev/null || fail "claude plugin validate . (run it to see why)"

# The skill is read in full every time, so adding a rule means merging or removing another. Do not raise the limit.
LIMIT=6000
f=plugins/lean-dev-flow/skills/lean-dev-flow/SKILL.md
n=$(python3 -c 'import sys; print(len(open(sys.argv[1], encoding="utf-8").read()))' "$f")
[ "$n" -le "$LIMIT" ] || fail "$f has $n characters, the limit is $LIMIT: merge or remove rules, or move text to references/"

# Files the skill names must exist.
s=${f%SKILL.md}
for r in $(grep -rhoE '(references|scripts)/[A-Za-z0-9_.-]+\.(md|py|sh)' "$s" --include='*.md' | sort -u); do
  [ -e "$s$r" ] || [ -e "$r" ] || [ -e "${s}templates/$r" ] || fail "$s names $r, which does not exist"
done

# Public repository: no paths of someone's machine.
git grep -nE '/(home|srv|Users)/[a-z]' -- plugins/lean-dev-flow && fail "a local path (see above)"

for t in plugins/*/hooks/test_*.py plugins/*/tests/test_*.py; do
  [ -e "$t" ] || continue
  python3 "$t" >/dev/null 2>&1 || fail "$t (run it to see why)"
done

# An installed plugin only updates when its version changes.
if git rev-parse -q --verify origin/main >/dev/null; then
  for p in plugins/*/; do
    git diff --quiet origin/main -- "$p" && continue
    v=$(git show "origin/main:${p}.claude-plugin/plugin.json" 2>/dev/null | grep '"version"')
    [ -n "$v" ] && [ "$v" = "$(grep '"version"' "${p}.claude-plugin/plugin.json")" ] && fail "$p changed but its version did not"
  done
fi
[ "$bad" = 0 ] && echo "OK (lean-dev-flow: $n of $LIMIT characters)"
exit "$bad"
