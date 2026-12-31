#!/usr/bin/env bash
# One private lane per agent: worktree, branch, temp folder, port. Run it inside the git repository.
#   lane.sh new --plan FILE|--no-plan WHY BASE NAME...   prints one block per agent to paste into its brief
#   lane.sh rm NAME...                          removes lanes whose work is committed and merged (their reports to archive/), refuses the others; new does it by itself a day after the merge
#   lane.sh review [--high] NAME...             prints the block for a reviewer's brief: the diff since the last review, the review file; it also starts the check, one of all these lanes merged together, once each of them has a commit: name each time all that go in together, also those not written yet and those reviewed already
#   lane.sh review --plan FILE NAME             prints the block for a review of a plan before any lane (read only), its report file
#   lane.sh merge [--no-review WHY] [--no-check WHY] NAME...   merges them here together once each has a review that says 擋合併 0 and the check passed on exactly the merged files; it waits for that check, so run it in the background. Stopped halfway, the same command goes on where it was
#   lane.sh status                              one line per lane with the next command, its check, files that two or more lanes change, merges without review or by hand, what piled up (old branches, build cache, programs left running); saved as status.md
# A lane called task-3, or x-task-3-4, does these tasks of its plan: review, merge and status then print which groups of the list (plan_slice.py) can start now. A lane has one of the
# places until its review says 擋合併 0 and 應修 0; one that waits for the user has none: write what for, one line, in <lane>/waiting. "lanes" in dev.json: places to begin with ("4"); the file places beside
# the lanes: the number now. "plans": the plan files, with spaces between, the most important first.
# --plan names the plan. It must have a section 驗收題目 or Review Focus (the questions the review will ask, written before the work) with
# at least one item: every block then tells its agent to answer them, so the implementer and the reviewer get the same.
# A review file is review-<first 12 characters of the commit reviewed>.md in the lane folder, and its first three lines are
# 擋合併 N / 應修 N / 小問題 N, one per line in this order. A new commit in the lane needs a new review, so a fix is reviewed again.
# review --high marks the lanes as high risk (permissions, money, keys, loss of data): the reviewer plants mistakes of its own, and merge wants
# line 4 of the review to be 放錯 K/N: N planted, 3 or more, K caught by the tests, each of the others an item 應修 (a test is missing; 擋合併 is
# for a program that does wrong). --no-review then only passes a commit that comes after one with such a review (a comment changed since).
# merge moves a branch in one place, its last step, and there both hold. Every lane is at a commit with such a review (or it only collects lanes
# that merge put into it, or --no-review WHY). The git tree of the lanes merged into this branch passed "check" in the last 24 hours (or
# --no-check WHY, for a tree that failed or a dev.json without "check"; or this branch is itself a lane made by new: its check comes when it is merged).
# The check runs on its own in the background (merge --ahead, started by review and by merge): one at a time, in a new worktree with
# the lanes merged on the tip of the branch. It ends when a lane gets a new commit (but see test_files), begins again when the branch moves; the last line of its log,
# <first lane>/check-*.log, says how it went. merge.turn and check.turn are locks of the kernel, free when their process is gone: never delete them.
# dev.json at the top of the repository (every key may be left out; the check reads it from the merged files, so commit it): "check", the one command that checks everything; "check_minutes", the most it
# may take, as a text (10 without it; more with the reason, "15: why"); "lane_setup", run by new in every new worktree at once, and before the check
# (LANE_MAIN is a checkout to copy from what git ignores); "lane_probe", run by new once in the first (are the tools there?): if one fails, new
# removes every lane it made and prints no block; "test_files", git patterns with spaces between ("web/test/ *_test.py"), files that no step of "check" but the tests reads: a commit of
# these alone lets a check that runs go on to its end (for a "check" that does not repeat what passed), and its review looks only at what the last one asked for (not when that said 擋合併, nor for --high). A decision file is in docs/decisions: line 1 待決定, 已決定：<the choice> or 已實作 <commit>;
# line 2 affects: ...; then the situation, the options, why. "new" lists the 已決定 ones in each block and in <lane>/decisions.
# merges.log: a line per lane merged (time, commit made, lane, head, seconds, its plan or -). checked.log: <tree> passed|failed|shown (merge printed the failure) <time> ...; - looked <time> <seconds> <lane>: a lane for a faster check went in, reviewed. passed-<tree>.log: what the last five passes printed.
# Lanes are in ${LANE_ROOT:-~/.cache/lanes}, outside the session's shared temp folder; the file lean-dev-flow-lanes in the repository's git folder names that folder for the plugin's hook. Ports start at ${LANE_PORT:-4300}.
# rm keeps the reports and reviews of a lane it removes, and when it was made, in archive/<name>-<YYYYmmdd-HHMMSS>/ (times kept).
# Trust: an agent could write a review file itself: these files catch mistakes, they do not stop an attack.
set -euo pipefail
verdict= # how the check went. Only its own run sets this: there the reason to stop becomes the last line of its log
die(){ if [ -n "$verdict" ]; then verdict="no result: $(printf %s "$*" | tr '\n' ' ')"; else echo "lane.sh: $*" >&2; fi; exit 1; }
usage(){ sed -n -e '2s/^# *//p' -e '3,40{/^#   lane\.sh /s/^# *//p;}' "$0" >&2; exit 1; }
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P); references=${here%/*}/references; codex=${CODEX_THREAD_ID:+1} # in Codex: its sandbox ends what a command leaves in the background (references/other-agents.md)
gitbin=$(type -P git) || die "git is not installed"
git(){ "$gitbin" "$@" 6<&- 7>&- 8>&- 9>&-; } # 8 and 9 hold our locks, 7 is the line to keeper(): what git leaves in the background (gc, a file system monitor) must not keep them
common=$(cd "$(git rev-parse --git-common-dir)" && pwd -P) || die "not in a git repository"
repo=$(git rev-parse --show-toplevel 2>/dev/null) || repo=$common
main=$(git worktree list --porcelain | sed -n '1s/^worktree //p'); [ -e "$main/.git" ] || main=$repo # the main checkout (a bare repository has none); $repo is the one we are in
all=${LANE_ROOT:-${XDG_CACHE_HOME:-$HOME/.cache}/lanes}
root=$all/$(basename "${common%/.git}" | tr -c 'A-Za-z0-9._\n' -)-$(printf %s "$common" | git hash-object --stdin | cut -c1-6)
folder(){ mkdir -p "$root"; [ -s "$root/since" ] || date +%s > "$root/since"; } # since: by_hand counts from then
tip(){ git rev-parse -q --verify "refs/heads/$1"; }
settings(){ # sets the variable KEY to the text of each KEY ($2...) in dev.json of folder $1 (without $1: this checkout), "" when it is not there.
  # Stops, saying why, when the file cannot be read, a value is not text, or python fails. -I: a json.py in the folder is not imported
  local text; text=$(cd "${1:-$repo}" && python3 -I -c '
import json, shlex, sys
def bad(why): print("dev.json%s: %s" % (sys.argv[1], why)); sys.exit(1)
try:
    with open("dev.json", encoding="utf-8") as f: d = json.load(f)
except FileNotFoundError: d = {}
except Exception as e: bad(e)
if not isinstance(d, dict): bad("not a JSON object")
for key in sys.argv[2:]:
    v = d.get(key, "")
    if key in d and (not isinstance(v, str) or not v.strip()): bad("\"%s\" must be a text that is not empty" % key)
    try: v.encode("utf-8")
    except UnicodeError as e: bad("\"%s\": %s" % (key, e))
    print("%s=%s" % (key, shlex.quote(v)))' "${1:+ as merged}" "${@:2}") || die "${text:-dev.json could not be read}"
  eval "$text"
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
  local n; for n in ${made_trees[@]+"${made_trees[@]}"}; do git worktree remove --force "$root/$n/tree" 2>/dev/null || true; git branch -qD "lane-$n" 2>/dev/null || true; done
  for n in ${made_dirs[@]+"${made_dirs[@]}"}; do rm -rf "${root:?}/${n:?}"; done
  git worktree prune 2>/dev/null || true
}
run_in(){ # runs the dev.json command $2 in lane $1's worktree, all of its output in $3
  (cd "$root/$1/tree" && TMPDIR=$root/$1/tmp LANE_MAIN=$repo exec bash -c "$2") < /dev/null > "$3" 2>&1
}
failed(){ { echo "lane.sh: $1 failed: $2"; echo "  the last 20 lines of its output:"; tail -n 20 "$3" | sed 's/^/    /'; } >&2; } # $1 failed: its command $2, the end of the output $3
bad_name(){ # why $1 cannot name a lane (prints it, exit 0), else exit 1. The one list of what lane.sh keeps in $root
  # without a dot: a lane of that name would share its folder (rm archive would delete the archive of every lane).
  [[ $1 =~ ^[A-Za-z0-9][A-Za-z0-9_-]*$ ]] || { echo "name $1: letters, digits, - and _ only"; return 0; }
  case $1 in archive|retro|since|plan-review-*) echo "name $1: lane.sh uses it in the lanes folder"; return 0 ;; esac
  return 1
}

new(){
  local base n p port others plan= noplan= dir=docs/decisions list paths lane_setup= lane_probe= pids=() bad= i why
  while :; do case ${1:-} in
    --plan) [ $# -gt 1 ] || usage; plan=$2; shift 2 ;;
    --no-plan) [ $# -gt 1 ] && [ -n "${2// }" ] || die "--no-plan needs a reason: lane.sh new --no-plan WHY BASE NAME..."; noplan=$2; shift 2 ;;
    *) break ;;
  esac; done
  [ $# -gt 1 ] || usage
  [ -z "$plan" ] || [ -z "$noplan" ] || die "--plan or --no-plan, not both"
  [ -n "$plan$noplan" ] || die "no --plan: the briefs would not say which questions the work must answer (how to write them: $references/acceptance.md). Without a plan: lane.sh new --no-plan WHY BASE NAME..."
  if [ -n "$plan" ]; then [ -f "$plan" ] || die "--plan $plan: no such file"
    awk '/^#+ /{on = /驗收題目|[Aa]cceptance questions|[Rr]eview [Ff]ocus/} on && /^ *([-*] |[0-9]+[.、] )/{n++} END{exit !n}' "$plan" \
      || die "--plan $plan: no section 驗收題目 (or Review Focus) with at least one item (write the questions the review will ask first, as $references/acceptance.md says)"
    plan=$(cd "$(dirname "$plan")" && pwd -P)/$(basename "$plan")
  fi
  base=$(git rev-parse -q --verify "$1^{commit}") || die "no commit $1"; shift
  settings "" lane_setup lane_probe; list=$(decided "$base" "$dir")
  for p in "$repo/$dir"/*.md; do # a decision made here but not in BASE would not reach the lanes
    [ -f "$p" ] && head -n 1 "$p" | grep -qE '^已決定[：:]' || continue
    git show "$base:$dir/${p##*/}" 2>/dev/null | cmp -s - "$p" || die "$p is decided but not committed as it is in ${base:0:12}: commit it, then lane.sh new from that commit"
  done
  [ -z "$(printf '%s\n' "$@" | sort | uniq -d)" ] || die "the same name twice"
  for n in "$@"; do ! why=$(bad_name "$n") || die "$why"
    ! git show-ref -q --verify "refs/heads/lane-$n" && [ ! -e "$root/$n" ] || die "lane $n exists already: lane.sh rm $n, or another name"
  done
  port=${LANE_PORT:-4300}; folder; echo "$root" > "$common/lean-dev-flow-lanes"; old >&2
  trap drop EXIT   # from here on, a failure or an interrupt removes every lane this run made, so none is half made
  for n in "$@"; do
    mkdir "$root/$n" 2>/dev/null || die "lane $n exists already: lane.sh rm $n, or another name"   # one at a time: two runs cannot both take it
    made_dirs+=("$n"); mkdir "$root/$n/tmp"; made_trees+=("$n")   # before: a failed add can leave the branch (lane-$n did not exist, and the folder is this run's)
    for i in 1 2 3 4 5; do why=$(git worktree add -q -B "lane-$n" "$root/$n/tree" "$base" 2>&1) && break; [ "$i" -lt 5 ] || die "lane $n: git worktree add failed: $why"; sleep 0.2; done   # again: git stops when the worktree of a check comes or goes meanwhile, and can leave the branch
    others=" $({ cat "$all"/*/*/port 2>/dev/null || true; } | tr '\n' ' ') "
    while [[ $others == *" $port "* ]] || (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null; do port=$((port+1)); done
    echo "$port" > "$root/$n/port"; echo "$base" > "$root/$n/base"; : > "$root/$n/report.md"
    [ -z "$plan" ] || echo "$plan" > "$root/$n/plan"
    paths=$([ -z "$list" ] || printf '%s\n' "$list" | while IFS= read -r p; do echo "$root/$n/tree/$p"; done)
    [ -z "$paths" ] || printf '%s\n' "$paths" > "$root/$n/decisions"
  done
  if [ -n "$lane_setup" ]; then # every worktree at once; the output of each in <lane>/setup.log
    for n in "$@"; do run_in "$n" "$lane_setup" "$root/$n/setup.log" & pids+=($!); done
    i=0; for n in "$@"; do wait "${pids[$i]}" || { failed "lane_setup in lane $n" "$lane_setup" "$root/$n/setup.log"; bad+=" $n"; }; i=$((i+1)); done
    [ -z "$bad" ] || die "lane_setup failed in$bad: no lane is kept ($*), fix dev.json or what it runs, then lane.sh new again"
  fi
  [ -z "$lane_probe" ] || run_in "$1" "$lane_probe" "$root/$1/probe.log" \
    || { failed "lane_probe in lane $1" "$lane_probe" "$root/$1/probe.log"; die "the tools are not there: no lane is kept ($*)"; }   # once: they are the same in every worktree
  for n in "$@"; do
    paths=$(cat "$root/$n/decisions" 2>/dev/null) || paths=
    echo "lane $n (work only here)
  worktree: $root/$n/tree
  branch:   lane-$n (commit here, do not merge or push)
  temp:     $root/$n/tmp (export TMPDIR to it, write to no shared temp folder)
  port:     $(cat "$root/$n/port")
  report:   $root/$n/report.md (write the hand-back here as well)
  waiting:  $([ -n "$codex" ] && echo "run a long command directly and wait until it ends: what is left in the background is killed" || echo "$here/bg.sh run NAME COMMAND..., then $here/bg.sh wait NAME (returns when it ends, or after 110 s: wait again)"). No command of over 5 minutes, not the whole check, not the full smoke test (unless the brief is to change it): commit and hand back, they run $([ -n "$codex" ] || echo "beside the review or ")at the merge"
    [ -z "$plan" ] || echo "  done:     every item under 驗收題目 or Review Focus in $plan answered with a command and its result; what only the whole program running can show: name the step of the check that does, do not start it yourself"
    if [ -n "$lane_setup" ]; then echo "  setup:   ran in this worktree: $lane_setup"; else echo "  setup:   none (no lane_setup in dev.json)"; fi
    if [ -n "$lane_probe" ]; then echo "  probe:   passed: $lane_probe"; else echo "  probe:   none (no lane_probe in dev.json)"; fi
    if [ -z "$paths" ]; then echo "  decisions: none"
    else echo "  decisions: $(printf '%s' "$paths" | tr '\n' ' ')  (implement each; in the report name each file and say done or not done and why; set its first line to 已實作 <commit> when done)"; fi
  done
  made_trees=() made_dirs=(); trap - EXIT
  [ -z "$noplan" ] || echo "$(date -u +%FT%TZ) new $* without a plan: $noplan" >> "$root/unreviewed.log"
  echo "after merging: lane.sh rm $*"; slow >&2 || true   # there it is read, also when the output is cut down to the blocks
}

kept(){ [ -n "$(git for-each-ref --contains "$1" --format='%(refname)' refs/heads refs/remotes | grep -vxF "refs/heads/$2")" ]; } # is this commit in a branch, here or on a remote, other than the lane's own?
archive(){ # copies the reports of lane $1 to a new archive/<name>-<time>/ (times kept) and prints that folder; fails: none is left
  local n=$1 to f; to=$root/archive/$n-$(date +%Y%m%d-%H%M%S)
  mkdir -p "$root/archive" || return 1; mkdir "$to" 2>/dev/null || { to=$to-$$; mkdir "$to"; } || return 1   # the same lane removed twice in one second
  for f in "$root/$n"/base "$root/$n"/report.md "$root/$n"/handback.md "$root/$n"/review-*.md; do
    [ ! -f "$f" ] || cp -p "$f" "$to/" || { rm -rf "${to:?}"; return 1; }
  done
  echo "$to"
}
remove(){
  local n tree bad=0 to why hand; [ $# -gt 0 ] || usage; hand=$(hands)   # before: a lane merged by a fast-forward is only seen while its branch is there
  for n in "$@"; do tree=$root/$n/tree
    if why=$(bad_name "$n"); then echo "no lane $n: $why" >&2; bad=1
    elif [ ! -d "$tree" ]; then echo "no lane $n" >&2; bad=1
    elif [ -n "$(git -C "$tree" status --porcelain --untracked-files=normal)" ]; then echo "kept $n: uncommitted work in $tree" >&2; bad=1
    elif ! kept "$(git -C "$tree" rev-parse HEAD)" "lane-$n" || ! kept "lane-$n" "lane-$n"; then echo "kept $n: commits in $tree that are not merged into another branch" >&2; bad=1
    elif ! mkdir "$root/$n/rm.lock" 2>/dev/null; then echo "kept $n: another lane.sh rm removes it now (if none does: rmdir $root/$n/rm.lock)" >&2; bad=1
    elif ! to=$(archive "$n"); then rmdir "${root:?}/${n:?}/rm.lock"; echo "kept $n: its reports could not be copied to $root/archive" >&2; bad=1
    elif ! git worktree remove "$tree"; then rm -rf "${to:?}"; rmdir "${root:?}/${n:?}/rm.lock"; echo "kept $n: git worktree remove failed" >&2; bad=1   # nothing removed: no archive
    else git branch -qD "lane-$n" && rm -rf "${root:?}/${n:?}" && echo "removed $n (reports in $to)" || bad=1; fi
  done
  [ -z "$hand" ] || echo "$hand"; return $bad
}

old(){ # new begins with this: nobody ran the "next: lane.sh rm" of merge, and 63 lanes held 8 GB. Removes, as rm does, each lane merged over a day ago with no commit since and no program in its folder
  local n head; { awk -v t="$(date -u -d '1 day ago' +%FT%TZ 2>/dev/null || date -u -v-1d +%FT%TZ)" '$1 < t { print $3, $4 }' "$root/merges.log" 2>/dev/null || true; } | while read -r n head; do
    [ ! -d "$root/$n/tree" ] || [[ $(tip "lane-$n") != "$head"* ]] || { readlink /proc/[0-9]*/cwd 2>/dev/null || true; } | grep -F "$root/$n/" > /dev/null || (remove "$n") < /dev/null || true; done; }
touched(){ # every file changed since a lane's base, committed or not: FILE<tab>LANE
  local tree n base; for tree in "$root"/*/tree; do n=${tree%/tree}; n=${n##*/}
    base=$(cat "$root/$n/base" 2>/dev/null) && tip "lane-$n" > /dev/null || continue
    { git -c core.quotePath=false diff --name-only "$base...lane-$n" --
      git -C "$tree" -c core.quotePath=false diff --name-only HEAD --
      git -C "$tree" -c core.quotePath=false ls-files --others --exclude-standard; } | sort -u | sed "s|\$|	$n|"
  done
}
overlap(){ # the files that two or more lanes change, and these lanes (exit 1 if there is one)
  local shared; shared=$(touched | awk -F '\t' '{ lanes[$1] = lanes[$1] " " $2; n[$1]++ } END { for (f in n) if (n[f] > 1) print f ":" lanes[f] }' | sort)
  [ -z "$shared" ] || { echo "$shared"; return 1; }
}
beside_plan(){ # prints which groups of the plans ("plans" in dev.json of checkout $1, else those of the lanes) can start now, from the branch there. A hint: when it fails it says nothing, with $2 that it failed
  ( plans= lanes= list=() all=(); settings "$1" plans lanes
    for n in "$root"/*/base; do n=${n%/base}; n=${n##*/}; ! c=$(tip "lane-$n") || all+=("$n=$c"); done
    if [ -n "$plans" ]; then read -r -a list <<< "$plans"; for n in "${!list[@]}"; do [[ ${list[$n]} = /* ]] || list[$n]=$1/${list[$n]}; [ -f "${list[$n]}" ] || echo "\"plans\" in dev.json: no file ${list[$n]}"; done
    else while IFS= read -r n; do list+=("$n"); done < <(cat "$root"/*/plan | sort -u); [ ${#list[@]} -gt 0 ] || exit 0; fi
    touched < /dev/null | python3 -I "$here/plan_slice.py" "${list[@]}" --next "$root" "$(git -C "$1" symbolic-ref -q --short HEAD || git -C "$1" rev-parse --short=12 HEAD)" "$(cat "$root/places" || echo "${lanes:-4}")" "$1" ${all[@]+"${all[@]}"} ) 2>/dev/null || [ -z "${2:-}" ] || echo "算不出現在能開哪一段：跑 plan_slice.py 看原因，或看 $root/places 是不是數字"
}
failed_reviews(){ local f c k=0; for f in "$root/$1"/review-*.md; do ! c=$(counts "$f" 2>/dev/null) || [[ $c == "0 0 "* ]] || k=$((k+1)); done; echo $k; } # how many reviews of lane $1 left something to mend
last_reviewed(){ # the newest commit of lane $1 that has a review file, else its base
  local n=$1 f sha best count=-1 c; best=$(cat "$root/$n/base")
  for f in "$root/$n"/review-*.md; do
    [ -s "$f" ] && sha=${f##*/review-} && sha=$(git rev-parse -q --verify "${sha%.md}^{commit}") && git merge-base --is-ancestor "$sha" "lane-$n" || continue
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
a_lane(){ [[ $1 =~ ^lane-([A-Za-z0-9][A-Za-z0-9_-]*)$ ]] && [ -s "$root/${BASH_REMATCH[1]}/base" ]; } # is branch $1 a lane that new made? The name alone does not say so: a main branch can be called lane-keeping
lane_dir(){ # stops unless $1 is a lane
  local why; ! why=$(bad_name "$1") || die "no lane $1: $why"; [ -d "$root/$1/tree" ] || die "no lane $1"
  [ -s "$root/$1/base" ] && tip "lane-$1" > /dev/null || die "lane $1 was not made by lane.sh new: it has no $root/$1/base, or no branch lane-$1"
}

# What merge and the check share. The lanes, the commit of each, the branch they go into; what together() made of them (the tip it began from, the
# lanes it merged, the last commit, its git tree); dev.json as merged; our folder, the worktree in it, the process group of the check
names=() heads=() into= start= merged=() commits=() at= tree= check= lane_setup= check_minutes= test_files= own= work= job= tick=${LANE_TICK:-1} # tick: seconds of a round of waiting
example='At the top of the repository, committed: {"check": "the one command that runs every test and starts the real program once"}'
wipe(){ # removes folder $1 with all in it. Folders only are made writable: a file here can be a hard link to the store of a package manager
  find "${1:?}" -type d ! -perm -700 -exec chmod u+rwx {} \; 2>/dev/null || true
  rm -rf "${1:?}" 2>/dev/null
}
lock(){ # takes the lock on the file open as descriptor $1; it is held until every process that has it open is gone. Exit 1: somebody has it
  local rc=0; python3 -I -c 'import fcntl, sys
try: fcntl.flock(int(sys.argv[1]), fcntl.LOCK_EX | fcntl.LOCK_NB)
except BlockingIOError: sys.exit(10)' "$1" || rc=$?
  case $rc in 0) ;; 10) return 1 ;; *) die "python3 could not take a lock ($rc)" ;; esac
}
only_tests(){ # did nothing but files of the patterns $1 (test_files in dev.json) change from commit $2 to $3, which comes after it? In doubt, or when dev.json changed: no
  local p list=(); read -r -d '' -a list <<< "$1" || true; [ ${#list[@]} -gt 0 ] || return 1
  for p in "${!list[@]}"; do list[$p]=":(top,exclude)${list[$p]}"; done; git merge-base --is-ancestor "$2" "$3" 2>/dev/null && git diff --quiet "$2" "$3" -- ':(top)dev.json' 2>/dev/null && git diff --quiet --no-relative --ignore-submodules=none "$2" "$3" -- ':(top)' "${list[@]}" 2>/dev/null
}
unchanged(){ # stops when a lane is no longer at the commit this is about; one that only changed files of the patterns $1 since may be
  local i now; for i in "${!names[@]}"; do now=$(tip "lane-${names[$i]}") || now=; [ -e "$root/${names[$i]}/base" ] && { [ "$now" = "${heads[$i]}" ] || only_tests "${1:-}" "${heads[$i]}" "$now"; } || die "lane ${names[$i]}: a commit came in after ${heads[$i]:0:12}, or the lane is gone. Nothing merged: lane.sh review ${names[$i]}, then merge again"; done
}
turn(){ # waits for $root/$1.turn, which one process has at a time, and writes into it who has it now ($2). Then makes our folder
  local said= f; exec 9>> "$root/$1.turn"
  until lock 9; do
    [ -n "$said" ] || { said=$(cat "$root/$1.turn"); [ -z "$said" ] || echo "waiting, one at a time. Now: $said"; }   # empty: just taken, its name comes
    sleep "$tick"; unchanged
  done
  echo "$2, since $(date +%H:%M)" > "$root/$1.turn"; touch "$root/checked.log"
  find "$root" -maxdepth 1 -type d -name "$1.[0-9]*" -mmin +120 | while IFS= read -r f; do git worktree unlock "$f/work" 2>/dev/null || true; wipe "$f" || true; done   # left by one that was killed
  own=$root/$1.$$ work=$own/work; wipe "$own" || true; mkdir "$own" "$own/tmp"
}
# Not covered: a run that gets TERM and then, during these rounds, KILL, with a check that ignores TERM. That check stays: keeper() is gone already
end_job(){ # ends the check: TERM to its process group, where nobody else is, 120 rounds to take down what it started, then KILL
  [ -n "$job" ] || return 0; echo >&7; local i=0   # keeper() is not needed any more
  ! kill -TERM -- "-$job" 2>/dev/null || while [ $((i++)) -lt 120 ] && kill -0 -- "-$job" 2>/dev/null; do sleep "$tick" 7>&-; done
  kill -KILL -- "-$job" 2>/dev/null || true; wait "$job" 2>/dev/null || true; job=
}
keeper(){ # runs in the process group of the check, and ends that group as end_job does when our run is gone without a word (kill -9): the pipe at 6 then
  # ends, where a line says that it is not needed. Being in the group it needs no number that others could have by now. It has the lock at 9: the next check waits for it
  ! read -r _ <&6 || exit 0   # INT, TERM and HUP are ignored since before it started: a check may end its group at once
  local i=0 me; me=$(exec sh -c 'echo $PPID'); kill -TERM 0
  while [ $((i++)) -lt 120 ] && ps -A -o pid=,ppid=,pgid=,stat= | awk -v me="$me" '{ group[$1] = $3 } $4 !~ /^Z/ && $1 != me && $2 != me { left[$3] }
    END { exit (me in group) && !(group[me] in left) }'; do sleep "$tick"; done   # others are left, or ps cannot say
  kill -KILL 0
}
tidy(){ # at every end: ends the check, removes our folder (nobody works there: all in it is in a branch already), says how the check went
  trap '' INT TERM HUP; end_job
  [ -z "$own" ] || wipe "$own" || verdict+="${verdict:+. And }could not remove all of $own (files of another user, as a container makes them?): remove it by hand"
  git worktree prune || true; [ -z "$verdict" ] || echo "$verdict"
}
owner(){ # the lane that has commit $1 among its own
  local b n; for b in "$root"/*/base; do n=${b%/base}; n=${n##*/}; ! git rev-list "$(cat "$b")..refs/heads/lane-$n" 2>/dev/null | grep -cx "$1" > /dev/null || { echo "$n"; break; }; done
}
together(){ # merges the lanes on the tip of $into, in a worktree of its own; no branch moves
  local i n head base f msg; merged=() commits=(); start=$(tip "$into") || die "there is no branch $into any more"
  wipe "$work" || true; git worktree prune || true; for i in 1 2 3 4 5; do msg=$(git worktree add -q --detach "$work" "$start" 2>&1) && break; [ "$i" -lt 5 ] || die "git worktree add failed, nothing merged: $msg"; sleep 0.2; done   # as in new
  for i in "${!names[@]}"; do
    n=${names[$i]} head=${heads[$i]}; base=$(cat "$root/$n/base" 2>/dev/null) || die "lane $n is gone: there is no $root/$n/base. Nothing merged"
    if git merge-base --is-ancestor "$head" "$start"; then [ -n "$at" ] || echo "lane $n: already in $into"; continue; fi
    if ! git -C "$work" merge-base --is-ancestor "$base" HEAD; then
      f=$(owner "$base"); msg="lane $n starts from ${base:0:12}, which is not in $into yet: it would bring along what passed no review of its own."
      [ -z "$f" ] || die "$msg It is from lane $f: that one first, or both in one go, in this order: lane.sh merge $f $n"
      die "$msg It is in no lane: merge the branch it is from first, or make a new lane from $into and take the lane's own commits over: git cherry-pick ${base:0:12}..lane-$n"
    fi
    if ! msg=$(git -C "$work" merge --no-ff --no-edit -m "Merge lane-$n" "$head" 2>&1); then
      f=$(git -C "$work" diff --name-only --diff-filter=U | tr '\n' ' '); [ -n "$f" ] || die "lane $n: git merge failed without a conflict, nothing merged: $(printf %s "$msg" | tail -3)"
      echo "Do not resolve the conflict here. The agent that wrote lane $n, in $root/$n/tree: git merge $into, resolve, run its tests, commit. Then lane.sh review $n and merge again"
      die "lane $n conflicts with $into${merged[*]:+ and ${merged[*]}} in ${f% }, nothing merged${merged[*]:+. First: lane.sh merge ${merged[*]}}"
    fi
    merged+=("$n"); commits+=("$(git -C "$work" rev-parse HEAD) $n ${head:0:12}")
  done
  at=$(git -C "$work" rev-parse HEAD); tree=$(git -C "$work" rev-parse 'HEAD^{tree}')
}
minutes(){ # prints the minutes of a check_minutes ($1): a whole number, above 10 only with the reason. Exit 1: it is not one
  [[ ${1:-10} =~ ^([1-9][0-9]{0,2})((:|：).*[^[:space:]].*)?$ ]] && { [ "${BASH_REMATCH[1]}" -le 10 ] || [ -n "${BASH_REMATCH[2]}" ]; } && echo "${BASH_REMATCH[1]}"
}
record(){ # reads dev.json as merged, and what checked.log says of $tree in the last 24 hours: state (passed, failed, shown, none), ago (minutes),
  # secs (of the pass), bad (the output of the last failure, or -)
  local r; settings "$work" check lane_setup check_minutes test_files
  limit=$(minutes "$check_minutes") || die "check_minutes in dev.json as merged is \"$check_minutes\": it must be whole minutes, and above 10 with the reason, as in \"15: why\""
  r=$(awk -v t="$tree" -v now="$(date +%s)" 'BEGIN { s = "none"; a = n = 0; b = "-" }
    $1 == t && $3 > now - 86400 { s = $2; a = int((now - $3) / 60); if (s == "passed") n = $4; if (s == "failed") b = $4 } END { print s, a, n, b }' "$root/checked.log") || r="none 0 0 -"; read -r state ago secs bad <<< "$r"
}
took(){ awk '$2 == "passed" { printf " %d:%02d\n", int($4 / 60), $4 % 60 }' "$root/checked.log" | tail -n "$1" | tr -d '\n'; } # minutes:seconds of the last $1 that passed
slowest(){ # says which step took longest in output $1 of a check ended after $2 minutes, when run_tests.py was what ran: its last line is then "stopped: ...; slowest: NAME 4 s, ..."
  grep -vE '^(/.*/)?lane\.sh: |^[[:space:]]*$' "$1" | tail -n 1 | awk -F '; slowest: ' -v all=$(($2 * 60)) '/^stopped: / { split($2, a, /[ ,]+/) }
    END { if (a[2] > 0) printf "The slowest step: %s, %d s, %d%% of that time. Make it shorter:", a[1], a[2], 100 * a[2] / all }'
}
faster(){ grep -qs '/references/faster-checks\.md$' "$root/$1/plan"; } # is lane $1 one for a faster check: is that guide its plan?
risky(){ ! faster "$1" || git diff --quiet --no-relative --ignore-submodules=none "$(cat "$root/$1/base")" "lane-$1" -- ':(top)' ':(top,exclude)*.md' || : > "$root/$1/high"; } # such a lane is high risk by itself once it changes more than text: no check says which check is gone
slow(){ # says that the whole check is slow, and the command that starts the work on it: the last pass and two more of the last five took 3 minutes or longer (a shorter one rarely makes anybody wait). In the 30 days after a lane for that went in: of the passes since, and 1.5 times what the check took then. Not in the first day of such a lane
  local n; awk -v now="$(date +%s)" '$2 == "looked" { at = $3; w = 1.5 * $4; n = 0 } $2 == "passed" { t[++n] = $4 }
    END { if (w < 180 || now - at > 2592000) w = 180; for (i = n; i > 0 && i > n - 5; i--) k += t[i] >= w; exit !(k > 2 && t[n] >= w) }' "$root/checked.log" 2>/dev/null || return 1
  n=$(grep -ls --null '/references/faster-checks\.md$' "$root"/*/plan | xargs -0 -r ls -t | head -n 1) || n=; [ -z "$n" ] || [ -z "$(find "$n" -mmin -1440)" ] || return 1
  echo "the whole check is slow: the last ones took$(took 5), and over 3 minutes somebody waits for it.$(! ls "$root"/passed-*.log > /dev/null 2>&1 || echo " What they printed: $root/passed-*.log")"
  [ -z "$n" ] || { n=${n%/plan}; echo "  lane ${n##*/} was made for this more than a day ago: bring it in, or lane.sh rm ${n##*/}"; return 0; }
  echo "  next, beside any other work, without asking (tell the user at the end): $(printf '%q new --plan %q' "$here/lane.sh" "$references/faster-checks.md") $(git -C "$main" symbolic-ref -q --short HEAD || git -C "$main" rev-parse --short=12 HEAD) faster-checks"$'\n'"  and an implementer with that block: the plan says how, what needs a yes, what to prove"
}
passed(){ # says how the check went that record() found
  printf 'passed%s: %s merged into %s, in %d:%02d' "$([ "$ago" = 0 ] || echo " $ago min ago")" "${merged[*]}" "$into" $((secs / 60)) $((secs % 60))
  [ "$secs" -lt $((limit * 36)) ] || printf '. That is %d of the %d minutes it may take: %s/faster-checks.md' $((secs / 60)) "$limit" "$references"
  [ "$bad" = - ] || printf '. It failed on the same files before, so it fails now and then: %s' "$root/$bad"
}
start_check(){ # starts the check of the lanes NAME=COMMIT ($2...) merged into the branch of checkout $1, on its own: it outlives this command. Sets log.
  # Exit 10: it runs already. A check holds a lock on its log until it ends: of two that start it at once one does, and no pid is trusted
  local id=${2#*=}; [ $# = 2 ] || id=$(printf '%s\n' "${@:2}" | git hash-object --stdin)
  id=check-${id:0:12}; log=$root/${2%%=*}/$id.log
  ( exec 8>> "$log" || exit 1; lock 8 || exit 10; rm -f "${log%.log}.rc" "${log%.log}.pid"   # those of an earlier run
    cd "$1" && BG_DIR=${log%/*} bash "$here/bg.sh" run "$id" bash "$here/lane.sh" merge --ahead "${@:2}" 9>&- > /dev/null )
}
alive(){ [ ! -e "${1%.log}.rc" ] && [ -e "$1" ] && ! (exec 8>> "$1"; lock 8) 2>/dev/null; } # does the check with log $1 still run?
beside(){ # starts the check of the lanes NAME=COMMIT ($2...) for checkout $1, and prints its log. Exit 1: none, as no branch or a lane is checked out there, or in Codex
  local b log rc=0; [ -z "$codex" ] && b=$(git -C "$1" symbolic-ref -q --short HEAD) && ! a_lane "$b" || return 1
  start_check "$@" || rc=$?; [ $rc = 0 ] || [ $rc = 10 ] || return 1
  echo "$log"
}

ahead(){ # the check in a run of its own (start_check): the lanes NAME=COMMIT... merged into the branch checked out here. Its last line says how it went
  local a rc state ago secs bad limit out rounds moved=0 f
  verdict="no result: ended before it was through; lane.sh merge runs it again"; trap tidy EXIT; trap 'exit 130' INT; trap 'exit 143' TERM HUP
  for a in "$@"; do names+=("${a%%=*}") heads+=("${a#*=}"); done
  into=$(git symbolic-ref -q --short HEAD) || die "no branch is checked out in $repo"
  echo "the check of $* merged into $into"; turn check "the check of ${names[*]} merged into $into"
  while :; do
    together; [ ${#merged[@]} -gt 0 ] || die "all in $into already: ${names[*]}"
    record; [ -n "$check" ] || die "dev.json as merged has no \"check\": lane.sh merge will refuse"
    [ "$state" != passed ] || { verdict=$(passed); exit 0; }
    out=$root/check-${at:0:12}.log rounds=0 rc=0; a=$(took 1)
    echo "running since $(date +%H:%M): ${merged[*]} merged into $into at ${start:0:9}, $limit minutes at most${a:+, last time$a}. All of its output: $out"
    f=$own/line.$moved; mkfifo "$f"; exec 7<> "$f" 6< "$f"; set -m   # a process group of its own, for end_job
    ( set +m; cd "$work" || exit 1; trap '' INT TERM HUP; keeper & f=$!; trap - INT TERM HUP; exec 6<&- 9>&-; unset BG_DIR; export TMPDIR=$own/tmp LANE_MAIN=$main CI=1
      if [ -n "$lane_setup" ] && ! bash -c "$lane_setup"; then rc=1; echo "lane.sh: lane_setup in dev.json failed: $lane_setup"; else trap : TERM; bash -c "$check" || rc=$?; fi   # the check may end what it started with kill 0: this shell is in its group
      [ $rc -le 128 ] || [ $rc -gt 159 ] || echo "lane.sh: the check ended with $rc, perhaps because of signal $((rc - 128)) (9: often the computer had no memory left)"
      kill -KILL "$f" 2>/dev/null || true; wait "$f" 2>/dev/null || true; exit $rc ) < /dev/null > "$out" 2>&1 7>&- 8>&- & job=$!
    set +m; while kill -0 "$job" 2>/dev/null; do
      unchanged "$test_files"
      [ "$(tip "$into")" = "$start" ] || { # what this checks is not what a merge would make any more
        end_job; rm -f "$out"; unchanged; [ $((++moved)) -lt 3 ] || die "$into moved 3 times while this ran"; echo "$into moved: once more, on its new tip"; continue 2; }
      [ "$rounds" -lt $((limit * 60)) ] || { rc=1; end_job; a=$(took 5); f=$(slowest "$out" "$limit") || f=
        echo "lane.sh: ended after $limit minutes, the most it may take (check_minutes in dev.json).${a:+ The last that passed took$a.} ${f:-What hangs, or became slow?} $references/faster-checks.md, 「先量：時間在等還是在算」" >> "$out"; break; }
      sleep "$tick" 7>&-; rounds=$((rounds + 1))   # not the clock: a computer that slept did not check meanwhile
    done
    [ -z "$job" ] || wait "$job" || rc=1; end_job   # what the check left running
    f=$(git -C "$work" status --porcelain --untracked-files=no | tr '\n' ' ')
    [ $rc != 0 ] || [ "$(git -C "$work" rev-parse HEAD)$f" = "$at" ] || { rc=1; echo "lane.sh: lane_setup or the check changed the files or the commit it checked, so what passed is not what would be merged: $f" >> "$out"; }
    break
  done
  if [ $rc = 0 ]; then echo "$tree passed $(date +%s) $rounds ${merged[*]}"; else echo "$tree failed $(date +%s) ${out##*/} ${merged[*]}"; fi >> "$root/checked.log"
  verdict="failed: ${merged[*]} merged into $into. All of its output: $out"; [ $rc = 0 ] || exit 1
  ago=0 secs=$rounds; verdict=$(passed); mv -f "$out" "$root/passed-${tree:0:12}.log" && ls -t "$root"/passed-*.log | tail -n +6 | while IFS= read -r f; do rm -f "$f"; done || true
}

review(){
  local one= plant bg n base last head plan high= to=$repo log= some= sent= lane_setup= go=() new= wait= f what tests
  if [ "${1:-}" = --plan ]; then # a plan before any lane: nothing to diff, a report folder of its own
    [ $# = 3 ] || usage; plan=$2 n=$3
    [[ $n =~ ^[A-Za-z0-9][A-Za-z0-9_-]*$ ]] || die "name $n: letters, digits, - and _ only"
    [ -f "$plan" ] || die "--plan $plan: no such file"
    mkdir -p "$root/plan-review-$n" && echo "$root" > "$common/lean-dev-flow-lanes"
    echo "review plan $n (read only: change nothing)
  plan:     $(cd "$(dirname "$plan")" && pwd -P)/$(basename "$plan")
  report:   $root/plan-review-$n/review.md (first three lines: 擋合併 N, 應修 N, 小問題 N)"
    return 0
  fi
  [ "${1:-}" != --high ] || { high=1; shift; }; [ $# -gt 0 ] || usage; [ -z "$(printf '%s\n' "$@" | sort | uniq -d)" ] || die "the same name twice"
  for n in "$@"; do lane_dir "$n"; [ ! "$repo" -ef "$root/$n/tree" ] || to=$main; done; settings "" lane_setup   # called in a lane itself: it goes into the main checkout
  tests=$(git -C "$main" show HEAD:dev.json 2>/dev/null | python3 -I -c 'import json, sys; print(json.load(sys.stdin)["test_files"])' 2>/dev/null) || tests=   # of the main checkout: no lane says itself what a review may skip
  for n in "$@"; do # one check of what goes in together: those with something to review, and those whose review lets them in. Not before each lane named has a commit: the one that comes later makes it useless
    last=$(last_reviewed "$n"); head=$(tip "lane-$n"); f=$root/$n/review-${head:0:12}.md; [ -z "$(settings "$root/$n/tree" check 2>/dev/null; echo "$check")$(settings "$to" check 2>/dev/null; echo "$check")" ] || some=1
    if [ "$head" = "$(cat "$root/$n/base")" ]; then wait+=" $n"; elif [ "$last" != "$head" ]; then go+=("$n=$head") new=1; elif [[ $(counts "$f" 2>/dev/null) = "0 "* ]]; then go+=("$n=$head"); fi
  done
  if [ -z "$new" ]; then :; elif [ -n "$wait" ]; then sent="lane.sh merge $* (not before each of them has a review that says so)"; elif [ -n "$some" ] && { log=$(beside "$to" "${go[@]}") || [ -n "$codex" ]; }; then one=1 sent="lane.sh merge ${go[*]%%=*}"; fi
  for n in "$@"; do
    base=$(cat "$root/$n/base"); last=$(last_reviewed "$n"); head=$(tip "lane-$n"); [[ -z $high || ( $# -gt 1 && $last = "$head" && $head != "$base" ) ]] || : > "$root/$n/high"; risky "$n"   # one reviewed already stays as it is, or its review would no longer let it in
    [ "$head" != "$base" ] || { echo "lane $n: no commit yet, so no check starts. When it has one: lane.sh review $* again. If the others go in without it: review them without $n now"; continue; }
    [ "$last" != "$head" ] || { echo "lane $n: nothing new since the review of ${head:0:12}$([ -z "$high" ] || [ -e "$root/$n/high" ] || echo ", so --high leaves it as it was; to mark it: lane.sh review --high $n")"; continue; }
    : > "$root/$n/handed"; what="a fix: review only this diff and the callers it touches"; f=$root/$n/review-${last:0:12}.md; [ -e "$root/$n/high" ] || [[ $(counts "$f" 2>/dev/null) != "0 "* ]] || ! only_tests "$tests" "$last" "$head" \
      || what="a fix of tests alone: is each item of $f done, would its test fail on that mistake? Another test that is missing is a 小問題 now"
    echo "review lane $n (read only: change nothing in it)
  worktree: $root/$n/tree
  diff:     git -C $root/$n/tree diff ${last:0:12}..${head:0:12}$([ "$last" = "$base" ] || echo "   ($what)")
  report:   $root/$n/review-${head:0:12}.md (first three lines, one per line: 擋合併 N, 應修 N, 小問題 N; lane.sh merge reads them)$(case $(failed_reviews "$n") in (0|1) ;; (2) printf '\n  round:    3, the last one: only what the last review left. Still 擋合併 or 應修 then: the user is asked' ;; (*) printf '\n  round:    more than 3: only with an answer of the user' ;; esac)
  check:    $(if [ -n "$log" ]; then echo "the whole check runs beside this review$([ ${#go[@]} = 1 ] || echo " (one for ${go[*]%%=*} merged together)"): do not wait for it, do not run it or start the whole program yourself. Add the last line of $log to your hand-back; a failure that this diff did not cause is no item"
    else echo "the whole check does not run now, but before this goes into the main branch: do not run it or start the whole program yourself"; fi)"
    [ ! -s "$root/$n/plan" ] || echo "  done:     every item under 驗收題目 or Review Focus in $(cat "$root/$n/plan") checked again"
    plant="python3 ${here%/*}/templates/scripts/mutate.py LIST.json --at ${head:0:12}${lane_setup:+ --setup $(printf %q "$lane_setup")}" bg="BG_DIR=$(printf %q "$root/$n/tmp") $here/bg.sh"; [ ! -e "$root/$n/high" ] || echo "  verify:   high risk: plant 3 or more mistakes of your own in $(faster "$n" && echo "the program, where the tests that this diff moves, splits, merges, runs side by side or not each time are to notice them; of a step that needs containers, compare the checks one by one before and after: each counts as one of N, one that is still made as one of K" || echo "this diff"), without reading the implementer's list ($([ -n "$codex" ] && echo "$plant, run in the worktree, the list in $root/$n/tmp, directly: wait until it ends" || echo "$bg run plant-${head:0:12} $plant, run in the worktree, the list in $root/$n/tmp: read the diff meanwhile, then $bg wait plant-${head:0:12}; the same again while it says still running, and read its whole log: it shows only the end"); it runs on its own copy of that commit, also while the implementer goes on in the worktree); line 4 of the report: 放錯 K/N (N planted, K caught); each one the tests did not catch is an item 應修 (a test is missing). 擋合併 is only for what the program itself does wrong"
    [ -n "$one$wait" ] || sent+="${sent:+, or }lane.sh merge $n"
  done
  [ -z "$sent" ] || beside_plan "$to"
  [ -z "$sent" ] || echo "Send the review now (not again where one of the same commit is under way), without waiting for a check. As soon as it says 擋合併 0 and 應修 0, $([ -n "$codex" ] && echo "directly, and wait until it ends" || echo "in the background (timeout 3600000)"): $sent. 小問題 go into the next piece: one more commit here, and the whole check runs again"
  [ -n "$some" ] || echo "dev.json has no \"check\", so lane.sh merge will refuse. $example"
}

collected(){ # prints the lanes in lane $1 when each commit of its own, up to $2, is a merge that lane.sh merge made: each had its review then. Else exit 1
  [ ! -e "$root/$1/high" ] && git rev-list --first-parent "$(cat "$root/$1/base")..$2" | awk 'NR == FNR { lane[$2] = $3; next }
    { if ($1 in lane) l = lane[$1] (l ? " " l : ""); else bad = 1 } END { if (bad || !l) exit 1; print l }' "$root/merges.log" - 2>/dev/null
}
approved(){ # may lane $1 go in at commit $2? Says so when it has no review of its own; stops when one is missing or says no
  local n=$1 head=$2 f=$root/$1/review-${2:0:12}.md c; risky "$n"
  c=$(git -C "$root/$n/tree" status --porcelain --untracked-files=normal) || die "lane $n: git status fails in $root/$n/tree"; [ -z "$c" ] || die "lane $n has uncommitted work in $root/$n/tree"
  if [ ! -s "$f" ]; then
    ! c=$(collected "$n" "$head") || { echo "lane $n: only collects $c, each let in by its own review"; return 0; }
    [ -n "$why" ] || die "lane $n: ${head:0:12} has no review. lane.sh review $n prints the reviewer's brief. Text only, or a fix you read yourself: lane.sh merge --no-review WHY $n"
    f=$root/$n/review-$(last_reviewed "$n" | cut -c1-12).md   # of the newest commit before this one that was reviewed
    [ ! -e "$root/$n/high" ] || { [ -s "$f" ] && c=$(counts "$f") && [ "${c%% *}" = 0 ] && planted "$f"; } \
      || die "lane $n is high risk: --no-review only lets a commit through that comes after a reviewed one (擋合併 0, 放錯 K/N), as when a comment changed since. This one does not: lane.sh review $n"
    echo "lane $n: not reviewed ($why)"; bare+=" $n "; return 0
  fi
  c=$(counts "$f") || die "lane $n: the first three lines of $f are not 擋合併 N, 應修 N, 小問題 N (one per line)"
  [ "${c%% *}" = 0 ] || die "lane $n: $f has 擋合併 ${c%% *}. Back to the agent that wrote it, then lane.sh review $n again"
  [ ! -e "$root/$n/high" ] || planted "$f" || die "lane $n is high risk (lane.sh review --high): line 4 of $f must be 放錯 K/N: N, the mistakes the reviewer planted itself, 3 or more; K, those the tests caught; the first three lines count each one not caught (N - K or more items)"
}
merge(){
  local why= nocheck= n i c rc bare= opts again ran= now old said= moved=0 state ago secs bad limit log= pairs=()
  while [[ ${1:-} == --* ]]; do
    [ "$1" != --ahead ] || { shift; ahead "$@"; return; }
    [ "$1" = --no-review ] || [ "$1" = --no-check ] || usage
    [ $# -gt 2 ] && [ -n "${2// }" ] || die "$1 needs a reason and a lane: lane.sh merge $1 WHY NAME..."
    if [ "$1" = --no-review ]; then why=$2; else nocheck=$2; fi; shift 2
  done
  [ $# -gt 0 ] || usage; [ -z "$(printf '%s\n' "$@" | sort | uniq -d)" ] || die "the same name twice"
  into=$(git symbolic-ref -q --short HEAD) || die "not on a branch"
  for n in "$@"; do lane_dir "$n"; [ "$into" != "lane-$n" ] || die "this is lane $n itself. Run it in the checkout it goes into: cd $(printf %q "$main") && lane.sh merge $*"; done
  c=$(git status --porcelain --untracked-files=no) || die "git status fails in $repo"; [ -z "$c" ] || die "uncommitted changes in this checkout: commit or stash them first"
  for n in "$@"; do c=$(tip "lane-$n"); approved "$n" "$c"; names+=("$n") heads+=("$c") pairs+=("$n=$c"); done   # look at all before merging any
  opts="lane.sh merge${why:+ --no-review $(printf %q "$why")}"; again="$opts $*"
  folder; trap tidy EXIT; trap 'exit 130' INT; trap 'exit 143' TERM HUP; turn merge "lane.sh merge $* into $into"
  while :; do # until the lanes, merged on the branch as it is now, are files that passed
    unchanged; [ -n "$at" ] && [ "$(tip "$into")" = "$start" ] || together; [ ${#merged[@]} -gt 0 ] || return 0   # the same tip and commits: the same files
    ! a_lane "$into" || { nocheck=; break; }
    record
    if [ "$state" = passed ]; then echo "the check $(passed)"; nocheck=; break; fi
    if [ -n "$nocheck" ]; then [ -z "$check" ] || [ "$bad" != - ] || die "--no-check is only for files whose check failed in the last 24 hours, and these were not checked yet. Nothing merged: $again"; break; fi
    [ -n "$check" ] || die "dev.json as merged has no \"check\", nothing merged. $example. Just this once without: $opts --no-check WHY $*"
    if [ "$state" = failed ]; then
      echo "$tree shown $(date +%s)" >> "$root/checked.log"   # so that the same command again checks again
      failed "the check of ${merged[*]} merged into $into" "$check" "$root/$bad" || true
      die "nothing merged. All of its output: $root/$bad
  The agent that wrote what fails, in its own worktree: git merge $into, fix, commit; then lane.sh review $([ ${#merged[@]} = 1 ] && echo "${merged[0]}" || echo NAME). What the check needs in a new worktree comes from lane_setup in dev.json$([ ${#merged[@]} = 1 ] || echo "
  The lanes that do not fail need not wait: lane.sh merge NAME...")
  By chance? The same command runs the check once more: $again
  It can only pass with another lane in? Both in one go, or first collected in a lane, which goes into $into with lane.sh merge too, never with git merge
  Not code? $opts --no-check WHY $*"
    fi
    [ "$ran" != "$start" ] || { tail -n 5 "$log" >&2 || true; die "the check ended without a result, nothing merged. Its log: $log. Once more: $again"; }
    rc=0; start_check "$repo" "${pairs[@]}" || rc=$?
    case $rc in 0) ran=$start ;; 10) ran= ;; *) die "the check could not be started, nothing merged" ;; esac
    echo "waiting for the check: $check. Its log: $log. When this command is stopped, the same one finds it again: $again"
    for c in "${commits[@]}"; do c=${c#* }; echo "  what builds on lane ${c% *} can start now: lane.sh new --plan FILE ${c#* } NAME"; done
    beside_plan "$repo"
    now=$start; while alive "$log"; do
      c=$(tail -n 1 "$log") || c=; [ "$c" = "$said" ] || { said=$c; echo "  $c"; }
      sleep "$tick"; unchanged; c=$(tip "$into") || c=; [ "$c" = "$now" ] || { now=$c moved=$((moved + 1)); }
      [ "$moved" -lt 3 ] || die "$into moved 3 times while the check ran, nothing merged. Commit nothing on it until this is in: $again"
    done
  done
  # The one place where a branch moves. The check took its time: look at everything once more
  unchanged; for i in "${!names[@]}"; do approved "${names[$i]}" "${heads[$i]}" > /dev/null; done
  [ "$(git symbolic-ref -q --short HEAD) $(git rev-parse HEAD)" = "$into $start" ] || die "$into moved, or another branch was checked out here. Nothing merged: $again"
  old=${limit:-10} was=$check; git diff --quiet "$start" "$at" -- ':(top)dev.json' || { old=$(settings "" check_minutes 2>/dev/null; minutes "$check_minutes") || old=10; was=$(settings "" check 2>/dev/null; echo "$check") || was=; }
  ( trap '' INT TERM HUP PIPE; git merge -q --ff-only "$at" || exit 1   # stopped here or not, read to its end or not: a branch that moved is written down
    for c in "${commits[@]}"; do n=${c#* }
      echo "$(date -u +%FT%TZ) $c ${SECONDS}s $(faster "${n% *}" && ! ls "$root/${n% *}"/review-*.md > /dev/null 2>&1 || cat "$root/${n% *}/plan" 2>/dev/null || echo -)" >> "$root/merges.log"
      [[ $bare != *" ${n% *} "* ]] || echo "$(date -u +%FT%TZ) $n into $into without review: $why" >> "$root/unreviewed.log"
      [ -z "$nocheck" ] || echo "$(date -u +%FT%TZ) $n into $into without check: $nocheck" >> "$root/unreviewed.log"
    done
    a_lane "$into" || while read -r _ c n _ _ plan; do   # also a lane that another one collected; a note that nobody reviewed has no plan in there
      [[ $plan != */references/faster-checks.md ]] || git merge-base --is-ancestor "$c" "$start" 2>/dev/null || ! git merge-base --is-ancestor "$c" "$at" 2>/dev/null || { echo "- looked $(date +%s) $([ "${state:-}" = passed ] && echo "$secs" || echo 0) $n" >> "$root/checked.log"; echo "lane $n was for a faster check. The last whole checks took$(took 5): tell the user what it brought"; }; done < "$root/merges.log"
    for c in "${commits[@]}"; do n=${c#* }; echo "merged ${n% *} into $into (${c:0:9})${nocheck:+, without check: $nocheck}"; done; exit 0 ) || die "$into could not move to the merged result, nothing merged: $again"
  [ -z "${limit:-}" ] || [ "$limit" -le "$old" ] || echo "check_minutes in dev.json went from $old to $limit with this merge: tell the user"
  [ -z "${limit:-}" ] || [ "$was" = "$check" ] || echo "check in dev.json went from ${was:-none} to ${check:-none} with this merge: tell the user"
  ! a_lane "$into" || ! { log=$(beside "$main" "${into#lane-}=$at") || [ -n "$codex" ]; } \
    || echo "${log:+the check of lane ${into#lane-} runs on its own, nobody waits for it: $log. }With all lanes in: cd $(printf %q "$main") && lane.sh merge ${into#lane-}"
  a_lane "$into" || beside_plan "$repo"
  echo "next: lane.sh rm ${merged[*]}"; [ "${state:-}" != passed ] || slow || true
}

by_hand(){ # merges of a lane branch into HEAD made since lane.sh keeps merges.log ($root/since), but not by lane.sh merge
  local since sha t p1 p2 rest tree n line; since=$(cat "$root/since" 2>/dev/null) || return 0
  git log --first-parent --merges -n 500 --format='%H %ct %P' HEAD | while read -r sha t p1 p2 rest; do
    [ "$t" -ge "$since" ] && ! grep -qF " $sha " "$root/merges.log" 2>/dev/null || continue
    n=$(git for-each-ref --points-at "$p2" --format='%(refname:short)' refs/heads | while read -r n; do ! a_lane "$n" || echo "$n"; done)
    [ -n "$n" ] || git log -1 --format=%s "$sha" | sed 's/ into .*//' | grep 'lane-' > /dev/null || continue   # its branch may be gone; not the "into lane-..." of the one it went into
    echo "${sha:0:12} $(git log -1 --format=%s "$sha")"
  done
  # a fast-forward (git merge lane-x when HEAD had not moved on) makes no merge commit: the lane's own commits are then on
  # HEAD's first-parent line, where lane.sh merge (--no-ff) never puts them. Not asked of the lane we are in: its commits are there anyway
  line=$(git rev-list --first-parent -n 500 HEAD)
  for tree in "$root"/*/tree; do n=${tree%/tree}; n=${n##*/}
    [ ! "$tree" -ef "$repo" ] && t=$(tip "lane-$n") && [ "$t" != "$(cat "$root/$n/base" 2>/dev/null)" ] && grep -qxF "$t" <<< "$line" || continue
    echo "${t:0:12} lane-$n fast-forward (no merge commit): $(git log -1 --format=%s "$t")"
  done
}
hands(){ local c; c=$(by_hand); [ -z "$c" ] || { echo "merged by hand, so neither review nor check was asked for:"; echo "$c" | sed 's/^/  /'; }; }
docker_(){ python3 -Ic 'import subprocess, sys
try: sys.exit(subprocess.run(["docker"] + sys.argv[1:], stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5).returncode)
except subprocess.TimeoutExpired: sys.exit(99)' "$@"; } # a docker that hangs must not hang status: 99
left(){ # programs that still run in a folder of the lanes an hour or more after what started them is gone: they make every check slower. Linux only (/proc)
  local p age name c all; all=$(cd "$root" && pwd -P)
  ps -A -o pid=,ppid=,etime=,comm= | awk '{ up[$1] = $2; age[$1] = $3; name[$1] = $4 }
    END { for (p in up) if (age[p] ~ /-|:.*:/ && (up[p] == 1 || name[up[p]] == "systemd") && name[p] !~ /^(tmux|screen|SCREEN)/) print p, age[p], name[p] }' | sort -n | while read -r p age name; do
    c=$(readlink "/proc/$p/cwd" 2>/dev/null) && [[ $c == "$all"/* ]] || continue
    echo "runs since $age and what started it is gone: $name, process $p, in ${c#"$all"/}. Look what it is and whether somebody needs it before you end it"   # no arguments: a secret can be among them
  done
}
debt(){ # what piles up and nobody sees, a line each with what clears it. status prints them, nothing is deleted; when in doubt it is left out
  local b c rc=0 image=
  # merged into the main branch, whatever is checked out here (git branch -d only asks HEAD). Left out: a branch in use, one that is still on a remote,
  # the usual names of branches that stay, and one whose reflog has a single entry (only made: somebody may just have started)
  for b in "$(git symbolic-ref -q refs/remotes/origin/HEAD | sed 's|^refs/remotes/origin/||')" main master ""; do [ -z "$b" ] || ! git show-ref -q --verify "refs/heads/$b" || break; done
  c=$([ -z "$b" ] || git for-each-ref --merged "refs/heads/$b" --format='%(if)%(worktreepath)%(then)%(else)%(refname:lstrip=2) %(upstream:track) %(upstream)%(end)' refs/heads |
    awk -v top="$b" '(NF == 1 || $2 == "[gone]") && $1 != top && $1 !~ /^(main|master|develop|development|dev|trunk|staging|production|release([\/-].*)?)$/ { print $1 }' |
    while IFS= read -r b; do [ "$(git reflog show --format=%h "refs/heads/$b" -- | grep -c .)" -le 1 ] || printf ' %q' "$b"; done)
  [ -z "$c" ] || echo "branches merged into $b: git branch -d --$c"
  c=$(git worktree list --porcelain | awk '/^worktree / { p = substr($0, 10) } /^prunable/ { printf "%s%s", s, p; s = ", " }')
  [ -z "$c" ] || echo "worktrees whose folder is gone: $c. Moved: git worktree repair NEW-PLACE. Deleted: git worktree prune (never before the repair, it forgets what was not committed)"
  c=$(awk 'END { print NR }' "$repo/CLAUDE.md" 2>/dev/null) || c=0; [ "$c" -le 100 ] || echo "CLAUDE.md has $c lines, every conversation reads them all: move details to docs/ until it has 100"
  left; type -P docker > /dev/null || return 0
  c=$(docker_ system df --format '{{.Type}} {{.Reclaimable}}') || rc=$?
  c=$(awk '/^Build Cache [0-9.]+[GT]B/ && ($3 ~ /TB/ || $3 + 0 >= 2) { print $3 }' <<< "$c"); [ -z "$c" ] || echo "build cache that nothing uses, $c (of every project here): docker builder prune -a (the next build is slow)"
  settings "" image; [ -z "$image" ] || [ "$rc" = 99 ] || c=$(docker_ images "$image" --format '{{.ID}} {{.Repository}}:{{.Tag}}') || rc=$?
  [ "$rc" != 99 ] || { echo "docker did not answer within 5 seconds: build cache and images not looked at"; return 0; }
  [ -z "$image" ] || awk '$2 !~ /:<none>$/ { if (!seen[$1]++) n++; list = list (id == "" ? "" : $1 == id ? " = " : ", ") $2; id = $1 }
    END { if (n > 2) print "more than two images, last built first: " list ". Keep the one that runs (docker ps) and the one to go back to, docker rmi the rest" }' <<< "$c"
}
status(){
  local tree n base head ahead state ask c f log out=$root/status.md
  [ $# = 0 ] || usage; folder
  { echo "lanes of $repo, $(date '+%F %H:%M'), checked out here: $(git symbolic-ref -q --short HEAD || git rev-parse --short HEAD)"; slow || true
    [ ! -s "$root/merge.turn" ] || (exec 9>> "$root/merge.turn"; lock 9) || echo "runs now: $(cat "$root/merge.turn")"
    for tree in "$root"/*/tree; do n=${tree%/tree}; n=${n##*/}; [ -d "$tree" ] || continue
      base=$(cat "$root/$n/base" 2>/dev/null) && head=$(tip "lane-$n") || { echo "$n: not made by lane.sh new (no file base, or no branch lane-$n), left out"; continue; }
      ahead=$(git rev-list --count "$base..$head"); f=$root/$n/review-${head:0:12}.md
      if [ "$ahead" = 0 ]; then state="no commit yet"
      elif git merge-base --is-ancestor "$head" HEAD; then state="merged: lane.sh rm $n"
      elif [ -s "$f" ] && c=$(counts "$f"); then
        if [ "${c%% *}" = 0 ]; then state="reviewed, 擋合併 0: lane.sh merge $n"; elif [ "$(failed_reviews "$n")" -gt 2 ]; then state="擋合併 ${c%% *} after 3 rounds: ask the user"; else state="擋合併 ${c%% *}: back to its agent, then lane.sh review $n"; fi
      elif c=$(collected "$n" "$head"); then state="collects $c, each reviewed: lane.sh merge $n"
      else state="needs review: lane.sh review $n"; fi
      [ -z "$(git -C "$tree" status --porcelain --untracked-files=normal)" ] || state="$state; uncommitted work"
      [ ! -s "$root/$n/waiting" ] || state="waits for the user: $(head -n 1 "$root/$n/waiting") (answered: rm $(printf %q "$root/$n/waiting")); $state"
      printf '%-16s %s %2d commit(s)  %s\n' "$n" "${head:0:9}" "$ahead" "$state"
      log=; for c in "$root"/*/check-*.log; do ! grep -q "${head:0:12}" "$c" 2>/dev/null || [ "$log" -nt "$c" ] || log=$c; done
      c=; [ -z "$log" ] || c=$(tail -n 1 "$log"); case $c in ""|passed*|"failed: "*|"no result: "*) ;; *) alive "$log" || c="cut off, lane.sh merge $n runs it again: $c" ;; esac
      [ -z "$c" ] || echo "    check: $c"
      ask=$(grep -m1 -E '決定' "$root/$n/handback.md" 2>/dev/null | cut -c1-120) || ask=; [ -z "$ask" ] || echo "    $ask"
      [ ! -s "$root/$n/report.md" ] || echo "    report: $root/$n/report.md"
    done
    c=$(overlap) || { echo "changed by two or more lanes:"; printf '%s\n' "$c" | sed 's/^/  /'; }
    beside_plan "$main" say
    [ ! -s "$root/unreviewed.log" ] || { echo "merged without review:"; sed 's/^/  /' "$root/unreviewed.log"; }
    hands
    c=$(debt) || c="$c (the rest could not be looked at)"; [ -z "$c" ] || { echo "piled up:"; printf '%s\n' "$c" | sed 's/^/  /'; }
    c=$(git status --porcelain --untracked-files=no); [ -z "$c" ] || { echo "uncommitted changes to tracked files in this checkout (lane.sh merge refuses until they are committed):"; printf '%s\n' "$c" | sed 's/^/  /'; }
  } | tee "$out"
  echo "saved to $out: a new conversation continues from this file"
}

case ${1:-} in new) shift; new "$@" ;; review) shift; review "$@" ;; merge) shift; merge "$@" ;; status) shift; status "$@" ;; rm) shift; remove "$@" ;; *) usage ;; esac
