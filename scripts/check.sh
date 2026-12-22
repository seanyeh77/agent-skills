#!/usr/bin/env bash
# Everything that must hold before a push. scripts/push.sh runs it.
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.." || exit 1
bad=0
fail(){ echo "FAIL $1" >&2; bad=1; }

claude plugin validate . >/dev/null || fail "claude plugin validate . (run it to see why)"

# SKILL.md is read in full every time, so adding a rule means merging or removing another.
# Limits only go down: after shortening a skill, lower its number. Do not raise one.
limit(){
  case $1 in
    slidev-decks) echo 24590 ;;
    pptx-decks) echo 23350 ;;
    motion-canvas) echo 9400 ;;
    lean-dev-flow) echo 5459 ;;
    teaching-materials-style) echo 6600 ;;
    ui-design-system) echo 12200 ;;
    bash-terminal-progress-ui) echo 10200 ;;
    *) echo 6000 ;;
  esac
}
# After a conversation is compacted only about the first 5,000 tokens of a skill are kept: say which sections
# start after that. Estimate: 4 ASCII characters or 1 other character per token.
measure(){ python3 -c '
import sys
text = open(sys.argv[1], encoding="utf-8").read()
tokens, lost, code = 0, [], False
for line in text.splitlines(True):
    code ^= line.startswith("```")
    if line.startswith("## ") and not code and tokens > 5000:
        lost.append(line[3:].strip())
    tokens += sum(0.25 if c < "\x80" else 1 for c in line)
print(len(text))
print("about %d tokens" % tokens + ("; lost after compaction: " + " | ".join(lost) if lost else ""))' "$1"; }
# The deck skills are longer than that. Every section must end before token 4,700 (the count is an estimate),
# except the ones named here: a script checks them, or they are values to look up again. Each line after the
# first is a trap that no script finds, so it must stay in front of them too.
late(){
  case $1 in
    slidev-decks) printf '%s\n' 'Checks before publishing|Look shared by every deck|Diagrams (any tool)' \
      'scripts/new_deck.py' 'scripts/check_slides.py' 'read this file again' '$clicks' 'fake bold' 'never skipped' 'Cover test' 'Two views of one thing' 'stands on its own' 'evidence, meaning, conclusion' ;;
    pptx-decks) printf '%s\n' 'Look shared by every deck|Diagrams (any tool)' \
      'scripts/check_pptx.py' 'read this file again' 'After Previous' 'Entrance effects only' 'grpId="0"' 'p:rCtr' 'never Summary Zoom' '10 pt or more' ;;
  esac
}
front(){ python3 -c '
import re, sys
text = open(sys.argv[1], encoding="utf-8").read()
names, *traps = sys.argv[2].splitlines()
names, tokens, kept, bad = names.split("|"), 0, "", []
for part in re.split(r"(?m)^(?=## )", text):
    name = part.splitlines()[0][3:].strip()
    tokens += sum(0.25 if c < "\x80" else 1 for c in part)
    if name in names:
        names.remove(name)
        continue
    kept += part
    if tokens > 4700:
        bad.append("section \"%s\" ends at token %d, after 4700: shorten what stands before it" % (name, tokens))
bad += ["no section \"%s\", update late() in check.sh" % n for n in names]
bad += ["\"%s\" is gone from the first part" % t for t in traps if t not in kept]
print("\n".join(bad))
sys.exit(bool(bad))' "$1" "$2"; }
sizes=
for s in plugins/*/skills/*/; do
  name=$(basename "$s"); f=${s}SKILL.md
  [ -f "$f" ] || { fail "$f does not exist"; continue; }
  m=$(measure "$f"); n=${m%%$'\n'*}; max=$(limit "$name")
  sizes+="  $name: $n of $max characters, ${m#*$'\n'}"$'\n'
  grep -qxE "name: \"?$name\"?" "$f" || fail "$f: the name in the frontmatter is not $name"
  [ "$n" -le "$max" ] || fail "$f has $n characters, the limit is $max: merge or remove rules"
  if [ -n "$(late "$name")" ]; then r=$(front "$f" "$(late "$name")") || fail "$f: $r"; fi
  # A reference that SKILL.md does not name is never read.
  for r in "$s"references/*.md; do
    [ -e "$r" ] || continue
    grep -qF "$(basename "$r")" "$f" || fail "$f does not mention $r"
  done
done
# lean-dev-flow grew in its code once SKILL.md had a limit, so its code has limits too. They only go down: to add, first
# remove; after a removal, lower the number. Code: .py and .sh files under the plugin not named test_*. Hooks: .py files in
# hooks/ that are not tests, leaving out run.py (it runs the others) and hook_log.py (it logs for them). Subcommands: the
# names in the case at the end of lane.sh. A count that cannot be made fails.
ldf=plugins/lean-dev-flow
code=$(find "$ldf" -type f \( -name '*.py' -o -name '*.sh' \) ! -name 'test_*' ! -path '*/__pycache__/*' -exec awk 'END{print NR}' {} + | awk '{n+=$1} END{print n+0}')
hooks=$(find "$ldf/hooks" -maxdepth 1 -type f -name '*.py' ! -name 'test_*' ! -name run.py ! -name hook_log.py | wc -l)
subs=$(grep -E '^case \$\{1:-\} in ' "$ldf/skills/lean-dev-flow/scripts/lane.sh" | grep -oE '[a-z]+\) shift' | wc -l)
at_most(){ # COUNT LIMIT WHAT
  if [ "$1" -lt 1 ]; then fail "$ldf: could not count its $3 (0 found): fix the count in check.sh"
  elif [ "$1" -gt "$2" ]; then fail "$ldf has $1 $3, the limit is $2: remove before adding"; fi
}
at_most "$code" 2645 "lines of code"
at_most "$hooks" 5 hooks
at_most "$subs" 5 "lane.sh subcommands"
sizes+="  lean-dev-flow code: $code of 2645 lines, $hooks of 5 hooks, $subs of 5 lane.sh subcommands"$'\n'
for p in plugins/*/; do
  grep -qF "\"./${p%/}\"" .claude-plugin/marketplace.json || fail "$p is not in marketplace.json"
done
# all installs every plugin as a dependency, and auto-update installs the ones added to it later.
missing=$(python3 -c '
import json, pathlib
deps = json.loads(pathlib.Path("plugins/all/.claude-plugin/plugin.json").read_text(encoding="utf-8"))["dependencies"]
names = [d if isinstance(d, str) else d["name"] for d in deps]
for p in sorted(pathlib.Path("plugins").glob("*/.claude-plugin/plugin.json")):
    n = json.loads(p.read_text(encoding="utf-8"))["name"]
    if n != "all" and n not in names: print(n)') || fail "could not read the dependencies of plugins/all"
[ -z "$missing" ] || fail "not in the dependencies of plugins/all (add it, then raise its version): $missing"
python3 scripts/sync_shared.py --check || fail "shared text (see above)"

# A rule marked 試行 (on trial) carries a date to decide by, and fails once that date passed.
r=$(python3 -c '
import datetime, pathlib, re, sys
bad, today = [], datetime.date.today().isoformat()
for skill in sorted(pathlib.Path("plugins").glob("*/skills/*")):
    for d in [skill / "SKILL.md", *sorted(skill.glob("references/*.md"))]:
        if not d.exists():
            continue
        for m in re.finditer(r"(?<!「)(?<!當時是)試行(?!規則)(到 (\d{4}-\d\d-\d\d))?", d.read_text(encoding="utf-8")):
            if not m.group(1):
                bad.append("%s: 試行 without a date: write 試行到 YYYY-MM-DD" % d)
            elif m.group(2) < today:
                bad.append("%s: 試行到 %s has passed: keep the rule (drop 試行), delete it, or set a new date" % (d, m.group(2)))
print("\n".join(bad)); sys.exit(bool(bad))') || fail "$r"

# Files that lean-dev-flow names must exist.
s=plugins/lean-dev-flow/skills/lean-dev-flow/
for r in $(grep -rhoE '(references|scripts)/[A-Za-z0-9_.-]+\.(md|py|sh)' "$s" --include='*.md' | sort -u); do
  [ -e "$s$r" ] || [ -e "$r" ] || [ -e "${s}templates/$r" ] || fail "$s names $r, which does not exist"
done

# Public repository: no paths of someone's machine, no compiled files.
git grep --untracked -nE '/(home|srv|Users)/[a-z]' -- plugins scripts CLAUDE.md ':!scripts/check.sh' && fail "a local path (see above)"
[ -z "$(git ls-files '*.pyc')" ] || fail "compiled Python files are tracked"

# Every test file uses a temporary folder of its own, so they run at the same time, at most 4 at once.
# The output of a failed one is printed: one that fails only beside the others would pass when run again to see why.
logs=$(mktemp -d); trap 'rm -rf "$logs"' EXIT
# The largest files first: they take the longest, and one started last is waited for alone.
failed=$(ls -S plugins/*/hooks/test_*.py plugins/*/tests/test_*.py scripts/test_*.py | tr '\n' '\0' \
  | xargs -0 -n 1 -P 4 sh -c 'python3 "$1" >"$0/${1##*/}.log" 2>&1 || echo "$1"' "$logs") || fail "the tests could not be run"
for t in $failed; do fail "$t"; tail -n 40 "$logs/${t##*/}.log" >&2; done

# An installed plugin only updates when its version changes.
if git rev-parse -q --verify origin/main >/dev/null; then
  for p in plugins/*/; do
    git diff --quiet origin/main -- "$p" && continue
    v=$(git show "origin/main:${p}.claude-plugin/plugin.json" 2>/dev/null | grep '"version"')
    [ -n "$v" ] && [ "$v" = "$(grep '"version"' "${p}.claude-plugin/plugin.json")" ] && fail "$p changed but its version did not"
  done
fi
[ "$bad" = 0 ] && printf 'OK\n%s' "$sizes"
exit "$bad"
