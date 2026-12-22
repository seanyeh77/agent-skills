#!/usr/bin/env bash
# One private lane per agent: worktree, branch, temp folder, port. Run it inside the git repository.
#   lane.sh new --plan FILE|--no-plan WHY BASE NAME...   prints one block per agent to paste into its brief
#   lane.sh rm NAME...                          removes lanes whose work is committed and merged (their reports to archive/), refuses the others
#   lane.sh review [--high] NAME...             prints the block for a reviewer's brief: the diff since the last review, the review file
#   lane.sh review --plan FILE NAME             prints the block for a review of a plan before any lane (read only), its report file
#   lane.sh merge [--no-review WHY] [--no-check WHY] NAME...   merges them here together, after one check of the merged result: heads whose review says 擋合併 0; a conflict merges nothing, a failed check only the lanes before the one it fails with
#   lane.sh status                              one line per lane with the next command, files that two or more lanes change, merges without review or by hand; saved as status.md
# --plan names the plan. It must have a section 驗收題目 or Review Focus (the questions the review will ask, written before the work) with
# at least one item: every block then tells its agent to answer them, so the implementer and the reviewer get the same.
# A review file is review-<first 12 characters of the commit reviewed>.md in the lane folder, and its first three lines are
# 擋合併 N / 應修 N / 小問題 N, one per line in this order. A new commit in the lane needs a new review, so a fix is reviewed again.
# review --high marks the lanes as high risk (permissions, money, keys, loss of data): the reviewer plants mistakes of its own,
# once the report has a line 實跑： (what the real program did), and merge wants line 4 of the review to be 放錯 K/N: N planted,
# 3 or more, K caught by the tests, the others each an item: 擋合併 if it can do great harm, else 應修 or 小問題. --no-review then only passes a commit that comes after one with such a review (a comment changed since).
# dev.json at the top of this checkout (every key may be left out): "check" is run by merge once on all its lanes merged
# together, in a new worktree (after "lane_setup"), before this branch moves. When it fails with two or more lanes, merge looks
# for the first lane it fails with (half of them at a time, each in a new worktree again), merges the lanes before that one,
# which passed, and names that one; when that is the last one, all are checked once more, and a pass is merged and said (flaky). "lane_setup" is run by new in every new worktree at once (LANE_MAIN is this checkout, for a
# file git ignores that it must copy), then "lane_probe" once in the first (are the tools there?): if one fails, new removes
# every lane it made and prints no block. A decision file is in docs/decisions: line 1 待決定, 已決定：<the choice> or 已實作 <commit>;
# line 2 affects: ...; then the situation, the options, why. "new" lists the 已決定 ones in each block and in <lane>/decisions.
# merges.log: a line per lane merged (time, commit made, lane, head, seconds the merge took), a line "failed" per merge that left
# lanes out, a line "flaky" per check that failed and then passed. plans.log: the commit and the plan of each lane merged, for ran() (a plan renamed or given through a link counts as another plan). The output of a failed check stays in the lanes folder (check-*.log).
# "new" names the lanes folder in the repository's git folder (lean-dev-flow-lanes): the plugin's hook finds the lanes there.
# Lanes are in ${LANE_ROOT:-~/.cache/lanes}, outside the session's shared temp folder. Ports start at ${LANE_PORT:-4300}.
# rm keeps the reports and reviews of a lane it removes, and when it was made, in archive/<name>-<YYYYmmdd-HHMMSS>/ (times kept).
# Trust: an agent could write a review file itself: these files catch mistakes, they do not stop an attack.
set -euo pipefail
die(){ echo "lane.sh: $*" >&2; exit 1; }
usage(){ sed -n -e '2s/^# *//p' -e '3,40{/^#   lane\.sh /s/^# *//p;}' "$0" >&2; exit 1; }
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)
common=$(cd "$(git rev-parse --git-common-dir)" && pwd -P) || die "not in a git repository"
repo=$(git rev-parse --show-toplevel 2>/dev/null) || repo=$common
all=${LANE_ROOT:-${XDG_CACHE_HOME:-$HOME/.cache}/lanes}
project=$(basename "${common%/.git}" | tr -c 'A-Za-z0-9._\n' -)
root=$all/$project-$(printf %s "$common" | git hash-object --stdin | cut -c1-6)

devjson(){ # prints the text of key $1 in dev.json at the top of this checkout. Exit 1: no dev.json or no such key.
  # Exit 2, saying why: the file cannot be read or the value is not text. Callers stop on 2 (st=0; v=$(devjson K) || st=$?).
  # Only exit 10 of python means "no key": anything it did not expect (a traceback, no python3) stops the caller.
  # -I: a json.py in this checkout is not imported.
  python3 -I -c '
import json, sys
def bad(why):
    print("lane.sh: %s: %s" % (sys.argv[1], why), file=sys.stderr)
    sys.exit(3)
try:
    with open(sys.argv[1], encoding="utf-8") as f:
        d = json.load(f)
except FileNotFoundError:
    sys.exit(10)
except Exception as e:
    bad(e)
if not isinstance(d, dict):
    bad("not a JSON object")
if sys.argv[2] not in d:
    sys.exit(10)
v = d[sys.argv[2]]
if not isinstance(v, str) or not v.strip():
    bad("\"%s\" must be a text that is not empty" % sys.argv[2])
try:
    v.encode("utf-8")
except UnicodeError as e:
    bad("\"%s\": %s" % (sys.argv[2], e))
print(v)' "$repo/dev.json" "$1" || return $(( $? == 10 ? 1 : 2 ))
}

decided(){ # the decision files in commit $1 whose first line is 已決定 (decided, not yet done), one path per line
  local d=$1 dir=$2 p first
  # -z: a name that is not ASCII comes as it is, not quoted ("\344..."), so git cat-file finds it
  git ls-tree -z --name-only "$d" -- "$dir/" | while IFS= read -r -d '' p; do
    case $p in *.md) ;; *) continue ;; esac
    first=$(git cat-file blob "$d:$p" | head -n 1) || [ -n "$first" ] || die "cannot read $p in ${d:0:12}"   # a long file: head ends git early (SIGPIPE)
    case $first in 已決定：*|已決定:*) echo "$p" ;; esac
  done
}

made_trees=() made_dirs=()
drop(){ # what this "new" made, when it cannot finish: a folder, and for made_trees the worktree and branch too
  local n
  for n in ${made_trees[@]+"${made_trees[@]}"}; do
    git worktree remove --force "$root/$n/tree" 2>/dev/null || true; git branch -qD "lane-$n" 2>/dev/null || true
  done
  for n in ${made_dirs[@]+"${made_dirs[@]}"}; do rm -rf "${root:?}/$n"; done
  git worktree prune 2>/dev/null || true
}

run_in(){ # runs the dev.json command $2 in lane $1's worktree, all of its output in $3
  (cd "$root/$1/tree" && TMPDIR=$root/$1/tmp LANE_MAIN=$repo exec bash -c "$2") < /dev/null > "$3" 2>&1
}

failed(){ # $1 failed: its command $2, the end of the output $3
  { echo "lane.sh: $1 failed: $2"; echo "  the last 20 lines of its output:"; tail -n 20 "$3" | sed 's/^/    /'; } >&2
}

bad_name(){ # why $1 cannot name a lane (prints it, exit 0), else exit 1. The one list of what lane.sh keeps in $root
  # without a dot: a lane of that name would share its folder (rm archive would delete the archive of every lane).
  [[ $1 =~ ^[A-Za-z0-9][A-Za-z0-9_-]*$ ]] || { echo "name $1: letters, digits, - and _ only"; return 0; }
  case $1 in archive|retro|since|plan-review-*) echo "name $1: lane.sh uses it in the lanes folder"; return 0 ;; esac
  return 1
}

ran(){ # prints the 實跑 commands of plan $1 with no line 實跑過：<commit> `that command` → <what it printed>, of a commit with the plan's first merged lane in it. Exit 1: a lane is merged and none has one. Something else run instead goes in brackets after the planned command, with why
  local sha p first= text ok
  while read -r sha p; do [ "$p" != "$1" ] || first=${first:-$sha}; done < <(cat "$root/plans.log" 2>/dev/null)
  [ -n "$first" ] || return 0
  text=$(awk '/^ *(```+[^`]*$|~~~)/{f = !f; next} !f' "$1")   # not the examples
  ok=$(sed -nE 's/^[[:space:]]*([-*] *)?\**實跑過\**(：|:)\** *`?([0-9a-f]{7,40})`? *`([^`]+)` *((（|\().+(）|\)))? *(→|->) *[^[:space:]<].*/\3 \4/p' <<< "$text" \
    | while read -r sha p; do ! git merge-base --is-ancestor "$first" "$sha" 2>/dev/null || printf '%s\n' "$p"; done)
  text=$(sed -nE 's/^[[:space:]]*[-*][[:space:]]*\**(實跑|Real run)\**(　|[[:space:]])*(：|:)\**(　|[[:space:]])*`([^`]+)`.*/\5/p' <<< "$text")
  grep -vxF -- "${ok:-/}" <<< "$text" || :
  [ -n "$ok" ] && grep -qxF -- "$ok" <<< "$text"
}

new(){
  local base n p port others plan= noplan= dir list paths setup= probe= st pids=() bad= i why left
  while :; do
    case ${1:-} in
      --plan) [ $# -gt 1 ] || usage; plan=$2; shift 2 ;;
      --no-plan) [ $# -gt 1 ] && [ -n "${2// }" ] || die "--no-plan needs a reason: lane.sh new --no-plan WHY BASE NAME..."; noplan=$2; shift 2 ;;
      *) break ;;
    esac
  done
  [ $# -gt 1 ] || usage
  guide=$(cd "$here/../references" && pwd -P)/acceptance.md
  [ -z "$plan" ] || [ -z "$noplan" ] || die "--plan or --no-plan, not both"
  if [ -z "$plan" ]; then
    [ -n "$noplan" ] || die "no --plan: the briefs would not say which questions the work must answer (how to write them: $guide). Without a plan: lane.sh new --no-plan WHY BASE NAME..."
  else
    [ -f "$plan" ] || die "--plan $plan: no such file"
    awk '/^#+ /{on = /驗收題目|[Aa]cceptance questions|[Rr]eview [Ff]ocus/} on && /^ *([-*] |[0-9]+[.、] )/{n++} END{exit !n}' "$plan" \
      || die "--plan $plan: no section 驗收題目 (or Review Focus) with at least one item (write the questions the review will ask first, as $guide says)"
    plan=$(cd "$(dirname "$plan")" && pwd -P)/$(basename "$plan")
    left=$(ran "$plan") || die "lanes of $plan are merged, but nobody ran what it says since. Run its first 實跑 on the merged result and write under it: - 實跑過：$(git rev-parse --short HEAD) \`the command as planned\` → <what it printed> (something else run instead: （改跑 \`...\`，why） after the command; commit the plan if git tracks it: merge refuses uncommitted changes). Not run yet: ${left:-the plan has no 實跑 line: add - 實跑：\`command\` → expected under a task, run it and write that down}. When it fails, or its own group was not started yet: lane.sh new --no-plan WHY for just that lane"
  fi
  base=$(git rev-parse -q --verify "$1^{commit}") || die "no commit $1"
  shift
  dir=docs/decisions
  st=0; setup=$(devjson lane_setup) || st=$?; [ "$st" -le 1 ] || exit 1
  st=0; probe=$(devjson lane_probe) || st=$?; [ "$st" -le 1 ] || exit 1
  list=$(decided "$base" "$dir")
  for p in "$repo/$dir"/*.md; do # a decision made here but not in BASE would not reach the lanes
    [ -f "$p" ] && head -n 1 "$p" | grep -qE '^已決定[：:]' || continue
    git show "$base:$dir/${p##*/}" 2>/dev/null | cmp -s - "$p" \
      || die "$p is decided but not committed as it is in ${base:0:12}: commit it, then lane.sh new from that commit"
  done
  [ -z "$(printf '%s\n' "$@" | sort | uniq -d)" ] || die "the same name twice"
  for n in "$@"; do
    ! why=$(bad_name "$n") || die "$why"
    ! git show-ref -q --verify "refs/heads/lane-$n" && [ ! -e "$root/$n" ] || die "lane $n exists already: lane.sh rm $n, or another name"
  done
  port=${LANE_PORT:-4300}
  mkdir -p "$root" && echo "$root" > "$common/lean-dev-flow-lanes"
  [ -s "$root/since" ] || date +%s > "$root/since"
  trap drop EXIT   # from here on, a failure or an interrupt removes every lane this run made, so none is half made
  for n in "$@"; do
    mkdir "$root/$n" 2>/dev/null || die "lane $n exists already: lane.sh rm $n, or another name"   # one at a time: two runs cannot both take it
    made_dirs+=("$n")
    mkdir "$root/$n/tmp"
    made_trees+=("$n")   # before: a failed add can leave the branch (lane-$n did not exist, and the folder is this run's)
    git worktree add -q -b "lane-$n" "$root/$n/tree" "$base" >&2 || die "lane $n: git worktree add failed"
    others=" $({ cat "$all"/*/*/port 2>/dev/null || true; } | tr '\n' ' ') "
    while [[ $others == *" $port "* ]] || (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null; do port=$((port+1)); done
    echo "$port" > "$root/$n/port"
    echo "$base" > "$root/$n/base"
    : > "$root/$n/report.md"
    [ -z "$plan" ] || echo "$plan" > "$root/$n/plan"
    paths=$([ -z "$list" ] || printf '%s\n' "$list" | while IFS= read -r p; do echo "$root/$n/tree/$p"; done)
    [ -z "$paths" ] || printf '%s\n' "$paths" > "$root/$n/decisions"
  done
  if [ -n "$setup" ]; then # every worktree at once; the output of each in <lane>/setup.log
    for n in "$@"; do run_in "$n" "$setup" "$root/$n/setup.log" & pids+=($!); done
    i=0; for n in "$@"; do wait "${pids[$i]}" || { failed "lane_setup in lane $n" "$setup" "$root/$n/setup.log"; bad+=" $n"; }; i=$((i+1)); done
    [ -z "$bad" ] || die "lane_setup failed in$bad: no lane is kept ($*), fix dev.json or what it runs, then lane.sh new again"
  fi
  if [ -n "$probe" ]; then # once: the tools are the same in every worktree
    run_in "$1" "$probe" "$root/$1/probe.log" || { failed "lane_probe in lane $1" "$probe" "$root/$1/probe.log"; die "the tools are not there: no lane is kept ($*)"; }
  fi
  for n in "$@"; do
    paths=$(cat "$root/$n/decisions" 2>/dev/null) || paths=
    echo "lane $n (work only here)
  worktree: $root/$n/tree
  branch:   lane-$n (commit here, do not merge or push)
  temp:     $root/$n/tmp (export TMPDIR to it, write to no shared temp folder)
  port:     $(cat "$root/$n/port")
  report:   $root/$n/report.md (write the hand-back here as well)"
    echo "  waiting:  $here/bg.sh run NAME COMMAND..., then $here/bg.sh wait NAME (returns when it ends, or after 110 s: wait again); hand back before a command of over 5 minutes"
    echo "  mutate:   python3 $(cd "$here/../templates/scripts" && pwd -P)/mutate.py --propose FILE... --base ${base:0:12} (after the real run of your task passed; it runs on its own copy; do not break the tree by hand: a stale .pyc or build can hide the break)"
    [ -z "$plan" ] || echo "  done:     every item under 驗收題目 or Review Focus in $plan answered with a command and its result"
    if [ -n "$setup" ]; then echo "  setup:   ran in this worktree: $setup"; else echo "  setup:   none (no lane_setup in dev.json)"; fi
    if [ -n "$probe" ]; then echo "  probe:   passed: $probe"; else echo "  probe:   none (no lane_probe in dev.json)"; fi
    if [ -z "$paths" ]; then echo "  decisions: none"
    else echo "  decisions: $(printf '%s' "$paths" | tr '\n' ' ')  (implement each; in the report name each file and say done or not done and why; set its first line to 已實作 <commit> when done)"; fi
  done
  made_trees=() made_dirs=(); trap - EXIT
  [ -z "$noplan" ] || echo "$(date -u +%FT%TZ) new $* without a plan: $noplan" >> "$root/unreviewed.log"
  echo "after merging: lane.sh rm $*"
}

kept(){ # is this commit in a branch, here or on a remote, other than the lane's own?
  [ -n "$(git for-each-ref --contains "$1" --format='%(refname)' refs/heads refs/remotes | grep -vxF "refs/heads/$2")" ]
}

archive(){ # copies the reports of lane $1 to a new archive/<name>-<time>/ (times kept) and prints that folder; fails: none is left
  local n=$1 to f
  to=$root/archive/$n-$(date +%Y%m%d-%H%M%S)
  mkdir -p "$root/archive" || return 1
  mkdir "$to" 2>/dev/null || { to=$to-$$; mkdir "$to"; } || return 1   # the same lane removed twice in one second
  for f in "$root/$n"/base "$root/$n"/report.md "$root/$n"/handback.md "$root/$n"/review-*.md; do
    [ -f "$f" ] || continue
    cp -p "$f" "$to/" || { rm -rf "$to"; return 1; }
  done
  echo "$to"
}

remove(){
  local n tree bad=0 to why
  [ $# -gt 0 ] || usage
  for n in "$@"; do
    tree=$root/$n/tree
    if why=$(bad_name "$n"); then echo "no lane $n: $why" >&2; bad=1
    elif [ ! -d "$tree" ]; then echo "no lane $n" >&2; bad=1
    elif [ -n "$(git -C "$tree" status --porcelain --untracked-files=normal)" ]; then echo "kept $n: uncommitted work in $tree" >&2; bad=1
    elif ! kept "$(git -C "$tree" rev-parse HEAD)" "lane-$n" || ! kept "lane-$n" "lane-$n"; then echo "kept $n: commits in $tree that are not merged into another branch" >&2; bad=1
    elif ! mkdir "$root/$n/rm.lock" 2>/dev/null; then echo "kept $n: another lane.sh rm removes it now (if none does: rmdir $root/$n/rm.lock)" >&2; bad=1
    elif ! to=$(archive "$n"); then rmdir "$root/$n/rm.lock"; echo "kept $n: its reports could not be copied to $root/archive" >&2; bad=1
    elif ! git worktree remove "$tree"; then rm -rf "$to"; rmdir "$root/$n/rm.lock"; echo "kept $n: git worktree remove failed" >&2; bad=1   # nothing removed: no archive
    else
      git branch -qD "lane-$n" && rm -rf "${root:?}/$n" && echo "removed $n (reports in $to)" || bad=1
    fi
  done
  return $bad
}

overlap(){ # every file changed since the lane's base, committed or not, and the lanes that change it (exit 1 if there is one)
  local tree n base shared
  shared=$(for tree in "$root"/*/tree; do
    [ -d "$tree" ] || continue
    n=$(basename "$(dirname "$tree")")
    base=$(cat "$root/$n/base" 2>/dev/null) || base=HEAD
    { git diff --name-only "$base...lane-$n" --
      git -C "$tree" diff --name-only HEAD --
      git -C "$tree" ls-files --others --exclude-standard; } | sort -u | sed "s|\$|\t$n|"
  done | awk -F '\t' '{ lanes[$1] = lanes[$1] " " $2; n[$1]++ } END { for (f in n) if (n[f] > 1) print f ":" lanes[f] }' | sort)
  [ -z "$shared" ] || { echo "$shared"; return 1; }
}

last_reviewed(){ # the newest commit of lane $1 that has a review file, else its base
  local n=$1 f sha best count=-1 c
  best=$(cat "$root/$n/base")
  for f in "$root/$n"/review-*.md; do
    [ -s "$f" ] || continue
    sha=${f##*/review-}; sha=$(git rev-parse -q --verify "${sha%.md}^{commit}") || continue
    git merge-base --is-ancestor "$sha" "lane-$n" || continue
    c=$(git rev-list --count "$sha"); [ "$c" -le "$count" ] || { count=$c; best=$sha; }
  done
  echo "$best"
}

counts(){ # prints "BLOCK SHOULD MINOR" when the first three lines of review file $1 are in the format, else fails
  awk 'NR == 1 && /^擋合併[:：]? *[0-9]+ *$/ { gsub(/[^0-9]/, ""); a = $0 }
       NR == 2 && /^應修[:：]? *[0-9]+ *$/ { gsub(/[^0-9]/, ""); b = $0 }
       NR == 3 && /^小問題[:：]? *[0-9]+ *$/ { gsub(/[^0-9]/, ""); c = $0 }
       NR == 3 { exit } END { if (a == "" || b == "" || c == "") exit 1; print a + 0, b + 0, c + 0 }' "$1"
}

planted(){ # is line 4 of review file $1 放錯 K/N, with N of 3 or more, and at least N - K items in its first three lines?
  local c; c=$(counts "$1") && [[ $(sed -n 4p "$1") =~ ^放錯(:|：)?\ *([0-9]+)/([0-9]+)\ *$ ]] || return 1
  [ $((10#${BASH_REMATCH[3]})) -ge 3 ] && [ $((10#${BASH_REMATCH[2]})) -le $((10#${BASH_REMATCH[3]})) ] && [ $((${c// /+})) -ge $((10#${BASH_REMATCH[3]} - 10#${BASH_REMATCH[2]})) ]
}

lane_dir(){ local why; ! why=$(bad_name "$1") || die "no lane $1: $why"; [ -d "$root/$1/tree" ] || die "no lane $1"; }

review(){
  local n base last head plan high= setup= st=0
  if [ "${1:-}" = --plan ]; then # a plan before any lane: nothing to diff, a report folder of its own
    [ $# = 3 ] || usage
    plan=$2 n=$3
    [[ $n =~ ^[A-Za-z0-9][A-Za-z0-9_-]*$ ]] || die "name $n: letters, digits, - and _ only"
    [ -f "$plan" ] || die "--plan $plan: no such file"
    plan=$(cd "$(dirname "$plan")" && pwd -P)/$(basename "$plan")
    mkdir -p "$root/plan-review-$n" && echo "$root" > "$common/lean-dev-flow-lanes"
    echo "review plan $n (read only: change nothing)
  plan:     $plan
  report:   $root/plan-review-$n/review.md (first three lines: 擋合併 N, 應修 N, 小問題 N)"
    return 0
  fi
  [ "${1:-}" != --high ] || { high=1; shift; }
  [ $# -gt 0 ] || usage
  for n in "$@"; do lane_dir "$n"
    [ -z "$high" ] || grep -qE '^[[:space:]]*([-*] *)?\**實跑\**(：|:)\**[[:space:]]*[^[:space:]*]' "$root/$n/report.md" || die "lane $n: $root/$n/report.md has no line 實跑：<the command and what it printed>, or 實跑：無，<why>. Run the real program before anybody plants mistakes"; done
  setup=$(devjson lane_setup) || st=$?; [ "$st" -le 1 ] || exit 1
  for n in "$@"; do
    [ -z "$high" ] || : > "$root/$n/high"
    base=$(cat "$root/$n/base"); last=$(last_reviewed "$n"); head=$(git rev-parse "lane-$n")
    [ "$last" != "$head" ] || { echo "lane $n: nothing new since the review of ${head:0:12}"; continue; }
    echo "review lane $n (read only: change nothing in it)
  worktree: $root/$n/tree
  diff:     git -C $root/$n/tree diff ${last:0:12}..${head:0:12}$([ "$last" = "$base" ] || echo "   (a fix: review only this diff and the callers it touches)")
  report:   $root/$n/review-${head:0:12}.md (first three lines, one per line: 擋合併 N, 應修 N, 小問題 N; lane.sh merge reads them)"
    [ ! -s "$root/$n/plan" ] || echo "  done:     every item under 驗收題目 or Review Focus in $(cat "$root/$n/plan") checked again"
    [ ! -e "$root/$n/high" ] || echo "  verify:   high risk: plant 3 or more mistakes of your own in this diff, without reading the implementer's list (python3 $(cd "$here/../templates/scripts" && pwd -P)/mutate.py LIST.json --at ${head:0:12}${setup:+ --setup $(printf %q "$setup")}, run in the worktree, the list in $root/$n/tmp: it runs on its own copy of that commit, also while the implementer goes on in the worktree); line 4 of the report: 放錯 K/N (N planted, K caught); each one not caught is an item: 擋合併 if it can lose data, open access, or get money or keys wrong, else 應修 or 小問題"
  done
}

work= job= left= # the worktree merge() makes for itself, the command that runs in it (a process group of its own), the lanes it has not merged
wipe(){ # removes folder $1 with all in it. Folders only are made writable: a file here can be a hard link to the store of a package manager
  find "$1" -type d ! -perm -700 -exec chmod u+rwx {} \; 2>/dev/null || true
  rm -rf "$1" 2>/dev/null
}
unlock(){ # ends that command, then removes the worktree (nobody works there: all in it is in a branch already) and the lock
  local sig=TERM i
  [ -z "$job" ] || for i in {1..100}; do kill -$sig -- "-$job" 2>/dev/null || break; sig=0; sleep 0.1; done   # ten seconds to end by itself
  [ -z "$job" ] || { kill -KILL -- "-$job" 2>/dev/null || true; wait "$job" 2>/dev/null || true; }
  [ -z "$left" ] || echo "$(date -u +%FT%TZ) failed ${SECONDS}s $left" >> "$root/merges.log"
  wipe "$root/merge.lock" || { mv "$root/merge.lock" "$root/left-$$" && echo "could not remove all of $root/left-$$: look at it and remove it by hand" >&2; } || true
  git worktree prune || true
}

in_work(){ # runs the dev.json command $1 in $work, all of its output in $2; stops with merge()
  set -m
  (cd "$work" && TMPDIR=$root/merge.lock/tmp LANE_MAIN=$repo exec bash -c "$1") < /dev/null > "$2" 2>&1 & job=$!
  set +m
  local rc=0; wait "$job" || rc=$?
  job=; return $rc
}

passes(){ # does dev.json's check pass on the first $1 of the lanes merged? Its output is in $log, removed after a pass.
  # After the first time: in a new worktree, set up again, so that nothing an earlier check or a later lane installed is there
  local k=$1 at setup st=0
  at=${commits[$((k-1))]%% *}; log=$root/check-${at:0:12}.log
  setup=$(devjson lane_setup) || st=$?; [ "$st" -le 1 ] || exit 1
  [ -z "$used" ] || { wipe "$work" && git worktree prune && git worktree add -q --detach "$work" "$at" >&2; } || die "git worktree add failed, nothing merged"
  used=1
  [ -z "$setup" ] || in_work "$setup" "$log" || { failed "lane_setup on the merged result" "$setup" "$log"; die "nothing merged"; }
  echo "check on the merged result (${merged[*]:0:$k}): $check"
  in_work "$check" "$log" || return 1
  [ "$(git -C "$work" rev-parse HEAD)" = "$at" ] && [ -z "$(git -C "$work" status --porcelain --untracked-files=no)" ] \
    || die "lane_setup or the check changed the files or the commit it checked, so it did not pass for what would be merged; nothing merged: $(git -C "$work" status --porcelain --untracked-files=no | head -5)"
  rm -f "$log"
}

merge(){
  local why= nocheck= n head f into c msg check= st=0 i merged=() heads=() commits=() plans=() start bare= log lo hi used=
  while :; do
    case ${1:-} in
      --no-review) [ $# -gt 2 ] && [ -n "${2// }" ] || die "--no-review needs a reason and a lane: lane.sh merge --no-review WHY NAME..."; why=$2; shift 2 ;;
      --no-check) [ $# -gt 2 ] && [ -n "${2// }" ] || die "--no-check needs a reason and a lane: lane.sh merge --no-check WHY NAME..."; nocheck=$2; shift 2 ;;
      *) break ;;
    esac
  done
  [ $# -gt 0 ] || usage
  [ -z "$(printf '%s\n' "$@" | sort | uniq -d)" ] || die "the same name twice"
  into=$(git symbolic-ref -q --short HEAD) || die "not on a branch"
  [ -z "$(git status --porcelain --untracked-files=no)" ] || die "uncommitted changes in this checkout: commit or stash them first"
  mkdir -p "$root"
  [ -s "$root/since" ] || date +%s > "$root/since"
  mkdir "$root/merge.lock" 2>/dev/null || die "another lane.sh merge runs now (if none does: rm -r $root/merge.lock)"
  trap unlock EXIT; trap 'exit 130' INT; trap 'exit 143' TERM HUP
  if [ -z "$nocheck" ]; then
    check=$(devjson check) || st=$?
    [ "$st" -le 1 ] || exit 1
    [ "$st" = 0 ] || echo "check:   none (no check in dev.json)"
  fi
  for n in "$@"; do # check every lane before merging any
    lane_dir "$n"
    [ -z "$(git -C "$root/$n/tree" status --porcelain --untracked-files=normal)" ] || die "lane $n has uncommitted work in $root/$n/tree"
    head=$(git rev-parse "lane-$n"); heads+=("$head")
    f=$root/$n/review-${head:0:12}.md
    if [ ! -s "$f" ]; then
      [ -n "$why" ] || die "lane $n: ${head:0:12} has no review. lane.sh review $n prints the reviewer's brief. Text only, or a fix you read yourself: lane.sh merge --no-review WHY $n"
      f=$root/$n/review-$(last_reviewed "$n" | cut -c1-12).md   # of the newest commit before this one that was reviewed
      [ ! -e "$root/$n/high" ] || { [ -s "$f" ] && c=$(counts "$f") && [ "${c%% *}" = 0 ] && planted "$f"; } \
        || die "lane $n is high risk: --no-review only lets a commit through that comes after a reviewed one (擋合併 0, 放錯 K/N), as when a comment changed since. This one does not: lane.sh review $n"
      echo "lane $n: not reviewed ($why)"; bare+=" $n "; continue
    fi
    c=$(counts "$f") || die "lane $n: the first three lines of $f are not 擋合併 N, 應修 N, 小問題 N (one per line)"
    [ "${c%% *}" = 0 ] || die "lane $n: $f has 擋合併 ${c%% *}. Back to the agent that wrote it, then lane.sh review $n again"
    [ ! -e "$root/$n/high" ] || planted "$f" \
      || die "lane $n is high risk (lane.sh review --high): line 4 of $f must be 放錯 K/N: N, the mistakes the reviewer planted itself, 3 or more; K, those the tests caught; the first three lines count each one not caught (N - K or more items)"
  done
  # All lanes are put together in a new worktree, checked there once, and only then does this branch move: what is checked is
  # what is merged, a failure merges nothing that did not pass, and no lane is touched.
  start=$(git rev-parse HEAD) i=0 work=$root/merge.lock/work left=$*
  mkdir "$root/merge.lock/tmp"
  git worktree prune && git worktree add -q --detach "$work" "$start" >&2 || die "git worktree add failed, nothing merged"
  for n in "$@"; do
    head=${heads[$i]}; i=$((i+1))   # the commit reviewed, even if the branch moved since
    if git merge-base --is-ancestor "$head" "$start"; then echo "lane $n: already in $into, nothing to merge"; continue; fi
    if ! msg=$(git -C "$work" merge --no-ff --no-edit -m "Merge lane-$n" "$head" 2>&1); then
      f=$(git -C "$work" diff --name-only --diff-filter=U)
      [ -n "$f" ] || die "lane $n: git merge failed without a conflict, nothing merged: $(printf %s "$msg" | tail -3)"
      echo "lane $n conflicts with $into${merged[*]:+ and ${merged[*]}}, so nothing is merged:"; printf '%s\n' "$f" | sed 's/^/  /'
      [ ${#merged[@]} = 0 ] || echo "First: lane.sh merge ${merged[*]}"
      echo "Do not resolve it here. The agent that wrote it, in $root/$n/tree: git merge $into, resolve, run the checks, commit. Then lane.sh review $n and merge again."
      return 1
    fi
    merged+=("$n"); commits+=("$(git -C "$work" rev-parse HEAD) $n ${head:0:12}")
  done
  lo=${#merged[@]} hi=
  [ "$lo" -gt 0 ] || { left=; return 0; }
  if [ -n "$check" ] && ! passes "$lo"; then
    hi=$lo lo=0 f=$log
    tail -n 20 "$f" | sed 's/^/  /' >&2
    while [ $((hi - lo)) -gt 1 ]; do
      i=$(((lo + hi) / 2))
      if passes "$i"; then lo=$i; else hi=$i f=$log; fi
    done
    if [ "$hi" = ${#merged[@]} ] && [ "$hi" -gt 1 ]; then # all of them failed, but only once: the lane, or the check itself?
      mv "$f" "${f%.log}-once.log"
      if passes "$hi"; then
        lo=$hi hi=
        echo "lane.sh: the check failed the first time and passed when run again on the same commit, so all is merged: it may fail now and then (偶發). The output of the failure: ${f%.log}-once.log" >&2
        echo "$(date -u +%FT%TZ) flaky ${f%.log}-once.log ${merged[*]}" >> "$root/merges.log"
      fi
    fi
  fi
  if [ -n "$hi" ]; then
    n=${merged[$((hi-1))]}
    echo "lane.sh: the check fails once lane $n is merged (all of its output: $f). It ran in a new worktree: what it needs there comes from lane_setup in dev.json. Back to the agent that wrote $n, in its own worktree: git merge $into, fix, commit. Not code: lane.sh merge --no-check WHY ${merged[*]:$lo}" >&2
    [ "$lo" = 0 ] || echo "  merged before it: ${merged[*]:0:$lo}" >&2
    [ "$hi" = ${#merged[@]} ] || echo "  not tried after it: ${merged[*]:$hi}" >&2
    [ "$lo" -gt 0 ] || die "nothing merged"
  fi
  i=0
  for n in "$@"; do [ "$(git rev-parse "lane-$n")" = "${heads[$i]}" ] || die "lane $n: a commit came in while the check ran, nothing merged: lane.sh review $n, then merge again"; i=$((i+1)); done
  [ "$(git symbolic-ref -q --short HEAD) $(git rev-parse HEAD)" = "$into $start" ] || die "$into moved, or another branch was checked out, while the check ran; nothing merged: merge again"
  git merge -q --ff-only "${commits[$((lo-1))]%% *}" || die "$into could not move to the checked result, nothing merged"
  left=${merged[*]:$lo}
  for c in "${commits[@]:0:$lo}"; do
    n=${c#* }
    echo "$(date -u +%FT%TZ) $c ${SECONDS}s" >> "$root/merges.log"
    [[ $bare != *" ${n% *} "* ]] || echo "$(date -u +%FT%TZ) $n into $into without review: $why" >> "$root/unreviewed.log"
    [ ! -s "$root/${n% *}/plan" ] || { f=$(cat "$root/${n% *}/plan"); echo "${c%% *} $f" >> "$root/plans.log"; [[ " ${plans[*]-} " == *" $f "* ]] || [ ! -f "$f" ] || plans+=("$f"); }
    [ -z "$nocheck" ] || echo "$(date -u +%FT%TZ) $n into $into without check: $nocheck" >> "$root/unreviewed.log"
    echo "merged ${n% *} into $into (${c:0:9})"
  done
  for f in ${plans[@]+"${plans[@]}"}; do { ran "$f" || :; } | while IFS= read -r c; do [ -z "$c" ] || echo "not run on the merged result yet, once its task is merged (實跑 in ${f##*/}): $c"; done; done
  if [ -n "$check" ]; then echo "next: lane.sh rm ${merged[*]:0:$lo}"; else echo "next: run the project's checks, then lane.sh rm $*"; fi
  [ -z "$hi" ]
}

by_hand(){ # merges of a lane branch into HEAD made since lane.sh keeps merges.log ($root/since), but not by lane.sh merge
  local since sha t p1 p2 rest tree n tip line
  since=$(cat "$root/since" 2>/dev/null) || return 0
  git log --first-parent --merges -n 500 --format='%H %ct %P' HEAD | while read -r sha t p1 p2 rest; do
    [ "$t" -ge "$since" ] || continue
    grep -qF " $sha " "$root/merges.log" 2>/dev/null && continue
    [ -n "$(git for-each-ref --points-at "$p2" --format=x 'refs/heads/lane-*')" ] || git log -1 --format=%s "$sha" | grep -q 'lane-' || continue
    echo "${sha:0:12} $(git log -1 --format=%s "$sha")"
  done
  # a fast-forward (git merge lane-x when HEAD had not moved on) makes no merge commit: the lane's own commits are then on
  # HEAD's first-parent line, where lane.sh merge (--no-ff) never puts them
  line=$(git rev-list --first-parent -n 500 HEAD)
  for tree in "$root"/*/tree; do
    [ -d "$tree" ] || continue
    n=$(basename "$(dirname "$tree")")
    tip=$(git rev-parse -q --verify "refs/heads/lane-$n") || continue
    [ "$tip" != "$(cat "$root/$n/base" 2>/dev/null)" ] || continue
    grep -qxF "$tip" <<< "$line" || continue
    echo "${tip:0:12} lane-$n fast-forward (no merge commit): $(git log -1 --format=%s "$tip")"
  done
}

status(){
  local tree n base head ahead state ask c f out=$root/status.md
  [ $# = 0 ] || usage
  mkdir -p "$root"
  [ -s "$root/since" ] || date +%s > "$root/since"
  { echo "lanes of $repo, $(date '+%F %H:%M'), checked out here: $(git symbolic-ref -q --short HEAD || git rev-parse --short HEAD)"
    for tree in "$root"/*/tree; do
      [ -d "$tree" ] || continue
      n=$(basename "$(dirname "$tree")"); base=$(cat "$root/$n/base"); head=$(git rev-parse "lane-$n")
      ahead=$(git rev-list --count "$base..$head"); f=$root/$n/review-${head:0:12}.md
      if [ "$ahead" = 0 ]; then state="no commit yet"
      elif git merge-base --is-ancestor "$head" HEAD; then state="merged: lane.sh rm $n"
      elif [ -s "$f" ] && c=$(counts "$f"); then
        if [ "${c%% *}" = 0 ]; then state="reviewed, 擋合併 0: lane.sh merge $n"; else state="擋合併 ${c%% *}: back to its agent, then lane.sh review $n"; fi
      else state="needs review: lane.sh review $n"; fi
      [ -z "$(git -C "$tree" status --porcelain --untracked-files=normal)" ] || state="$state; uncommitted work"
      printf '%-16s %s %2d commit(s)  %s\n' "$n" "${head:0:9}" "$ahead" "$state"
      ask=$(grep -m1 -E '決定' "$root/$n/handback.md" 2>/dev/null | cut -c1-120) || ask=
      [ -z "$ask" ] || echo "    $ask"
      [ ! -s "$root/$n/report.md" ] || echo "    report: $root/$n/report.md"
    done
    c=$(overlap) || { echo "changed by two or more lanes:"; printf '%s\n' "$c" | sed 's/^/  /'; }
    [ ! -s "$root/unreviewed.log" ] || { echo "merged without review:"; sed 's/^/  /' "$root/unreviewed.log"; }
    c=$(by_hand); [ -z "$c" ] || { echo "merged by hand, so neither review nor check was asked for (手動合併，沒經過檢查):"; printf '%s\n' "$c" | sed 's/^/  /'; }
    c=$(git status --porcelain --untracked-files=no); [ -z "$c" ] || { echo "uncommitted changes to tracked files in this checkout (lane.sh merge refuses until they are committed):"; printf '%s\n' "$c" | sed 's/^/  /'; }
  } | tee "$out"
  echo "saved to $out: a new conversation continues from this file"
}

case ${1:-} in new) shift; new "$@" ;; review) shift; review "$@" ;; merge) shift; merge "$@" ;; status) shift; status "$@" ;; rm) shift; remove "$@" ;; *) usage ;; esac
