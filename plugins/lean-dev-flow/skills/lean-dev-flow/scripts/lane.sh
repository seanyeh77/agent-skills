#!/usr/bin/env bash
# One private lane per agent: worktree, branch, temp folder, port. Run it inside the git repository.
#   lane.sh new [--plan FILE] [--copy PATH]... BASE NAME...   prints one block per agent to paste into its brief
#   lane.sh rm NAME...                          removes lanes whose work is committed and merged, refuses the others
#   lane.sh overlap                             files that two or more lanes change (exit 1), committed or not; silent if none
#   lane.sh review NAME...                      prints the block for a reviewer's brief: the diff since the last review, the review file
#   lane.sh merge [--no-review WHY] NAME...     merges into the branch checked out here: only a head whose review says 擋合併 0; undoes a conflict
#   lane.sh status                              one line per lane with the next command, overlaps, merges without review; saved as status.md
# --copy takes an ignored file or folder of this checkout along, such as node_modules. A real copy: a link is not matched
# by the pattern "node_modules/". Do not copy a Python venv, it contains its own path.
# Each block names a report file in the lane folder: the agent writes its hand-back there too, so it survives a stalled session.
# --plan names the plan. It must have a section 驗收題目 or Review Focus (the questions the review will ask, written before the work) with
# at least one item: every block then tells its agent to answer them, so the implementer and the reviewer get the same.
# A review file is review-<first 12 characters of the commit reviewed>.md in the lane folder, and its first three lines are
# 擋合併 N / 應修 N / 小問題 N, one per line in this order. A new commit in the lane needs a new review, so a fix is reviewed again.
# "new" names the lanes folder in the repository's git folder (lean-dev-flow-lanes): the plugin's hook finds the lanes there.
# Lanes are in ${LANE_ROOT:-~/.cache/lanes}, outside the session's shared temp folder. Ports start at ${LANE_PORT:-4300}.
set -euo pipefail
die(){ echo "lane.sh: $*" >&2; exit 1; }
usage(){ sed -n '2,7s/^# *//p' "$0" >&2; exit 1; }
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)
common=$(cd "$(git rev-parse --git-common-dir)" && pwd -P) || die "not in a git repository"
repo=$(git rev-parse --show-toplevel 2>/dev/null) || repo=$common
all=${LANE_ROOT:-${XDG_CACHE_HOME:-$HOME/.cache}/lanes}
project=$(basename "${common%/.git}" | tr -c 'A-Za-z0-9._\n' -)
root=$all/$project-$(printf %s "$common" | git hash-object --stdin | cut -c1-6)

drop(){ # what "new" made, when it cannot finish
  git worktree remove --force "$root/$1/tree"; git branch -qD "lane-$1"; rm -rf "${root:?}/$1"
}

new(){
  local copies=() base n p port others plan=
  while :; do
    case ${1:-} in
      --copy) [ $# -gt 1 ] || usage; copies+=("${2%/}"); shift 2 ;;
      --plan) [ $# -gt 1 ] || usage; plan=$2; shift 2 ;;
      *) break ;;
    esac
  done
  [ $# -gt 1 ] || usage
  guide=$(cd "$here/../references" && pwd -P)/acceptance.md
  if [ -z "$plan" ]; then echo "lane.sh: no --plan: the briefs do not say which questions the work must answer (how to write them: $guide)" >&2
  else
    [ -f "$plan" ] || die "--plan $plan: no such file"
    awk '/^#+ /{on = /驗收題目|[Aa]cceptance questions|[Rr]eview [Ff]ocus/} on && /^ *([-*] |[0-9]+[.、] )/{n++} END{exit !n}' "$plan" \
      || die "--plan $plan: no section 驗收題目 (or Review Focus) with at least one item (write the questions the review will ask first, as $guide says)"
    plan=$(cd "$(dirname "$plan")" && pwd -P)/$(basename "$plan")
  fi
  base=$(git rev-parse -q --verify "$1^{commit}") || die "no commit $1"
  shift
  [ -z "$(printf '%s\n' "$@" | sort | uniq -d)" ] || die "the same name twice"
  for n in "$@"; do
    [[ $n =~ ^[A-Za-z0-9][A-Za-z0-9_-]*$ ]] || die "name $n: letters, digits, - and _ only"
    ! git show-ref -q --verify "refs/heads/lane-$n" && [ ! -e "$root/$n" ] || die "lane $n exists already: lane.sh rm $n, or another name"
  done
  for p in ${copies[@]+"${copies[@]}"}; do
    case /$p/ in //*|*/../*) die "--copy $p: a path inside the repository" ;; esac
    [ -e "$repo/$p" ] || die "--copy $p: not in $repo"
  done
  port=${LANE_PORT:-4300}
  mkdir -p "$root" && echo "$root" > "$common/lean-dev-flow-lanes"
  for n in "$@"; do
    mkdir -p "$root/$n/tmp"
    git worktree add -q -b "lane-$n" "$root/$n/tree" "$base" >&2
    for p in ${copies[@]+"${copies[@]}"}; do
      [ ! -e "$root/$n/tree/$p" ] || { drop "$n"; die "--copy $p: already in the branch"; }
      mkdir -p "$(dirname "$root/$n/tree/$p")"
      if [ -d "$repo/$p" ]; then mkdir "$root/$n/tree/$p"; cp -a "$repo/$p/." "$root/$n/tree/$p/"; else cp -L "$repo/$p" "$root/$n/tree/$p"; fi
    done
    [ -z "$(git -C "$root/$n/tree" status --porcelain --untracked-files=normal)" ] || { drop "$n"; die "git does not ignore what --copy brings: add it to .gitignore first"; }
    others=" $({ cat "$all"/*/*/port 2>/dev/null || true; } | tr '\n' ' ') "
    while [[ $others == *" $port "* ]] || (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null; do port=$((port+1)); done
    echo "$port" > "$root/$n/port"
    echo "$base" > "$root/$n/base"
    : > "$root/$n/report.md"
    [ -z "$plan" ] || echo "$plan" > "$root/$n/plan"
    cat <<EOF
lane $n (work only here)
  worktree: $root/$n/tree
  branch:   lane-$n (commit here, do not merge or push)
  temp:     $root/$n/tmp (export TMPDIR to it, write to no shared temp folder)
  port:     $port
  report:   $root/$n/report.md (write the hand-back here as well)
EOF
    echo "  waiting:  $here/bg.sh run NAME COMMAND..., then $here/bg.sh wait NAME (returns when it ends); hand back before a command of over 5 minutes"
    echo "  mutate:   python3 $(cd "$here/../templates/scripts" && pwd -P)/mutate.py --propose FILE... --base ${base:0:12} (it runs on its own copy; do not break the tree by hand: a stale .pyc or build can hide the break)"
    [ -z "$plan" ] || echo "  done:     every item under 驗收題目 or Review Focus in $plan answered with a command and its result"
  done
  echo "after merging: lane.sh rm $*"
}

kept(){ # is this commit in a branch, here or on a remote, other than the lane's own?
  [ -n "$(git for-each-ref --contains "$1" --format='%(refname)' refs/heads refs/remotes | grep -vxF "refs/heads/$2")" ]
}

remove(){
  local n tree bad=0
  [ $# -gt 0 ] || usage
  for n in "$@"; do
    tree=$root/$n/tree
    if [[ ! $n =~ ^[A-Za-z0-9][A-Za-z0-9_-]*$ ]] || [ ! -d "$tree" ]; then echo "no lane $n" >&2; bad=1
    elif [ -n "$(git -C "$tree" status --porcelain --untracked-files=normal)" ]; then echo "kept $n: uncommitted work in $tree" >&2; bad=1
    elif ! kept "$(git -C "$tree" rev-parse HEAD)" "lane-$n" || ! kept "lane-$n" "lane-$n"; then echo "kept $n: commits in $tree that are not merged into another branch" >&2; bad=1
    else
      git worktree remove "$tree" && git branch -qD "lane-$n" && rm -rf "${root:?}/$n" && echo "removed $n" || bad=1
    fi
  done
  return $bad
}

overlap(){ # every file changed since the lane's base, committed or not, and the lanes that change it
  local tree n base shared
  [ $# = 0 ] || usage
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

lane_dir(){ [[ $1 =~ ^[A-Za-z0-9][A-Za-z0-9_-]*$ ]] && [ -d "$root/$1/tree" ] || die "no lane $1"; }

review(){
  local n base last head
  [ $# -gt 0 ] || usage
  for n in "$@"; do lane_dir "$n"; done
  for n in "$@"; do
    base=$(cat "$root/$n/base"); last=$(last_reviewed "$n"); head=$(git rev-parse "lane-$n")
    [ "$last" != "$head" ] || { echo "lane $n: nothing new since the review of ${head:0:12}"; continue; }
    cat <<EOF
review lane $n (read only: change nothing in it)
  worktree: $root/$n/tree
  diff:     git -C $root/$n/tree diff ${last:0:12}..${head:0:12}$([ "$last" = "$base" ] || echo "   (a fix: review only this diff and the callers it touches)")
  report:   $root/$n/review-${head:0:12}.md (first three lines, one per line: 擋合併 N, 應修 N, 小問題 N; lane.sh merge reads them)
EOF
    [ ! -s "$root/$n/plan" ] || echo "  done:     every item under 驗收題目 or Review Focus in $(cat "$root/$n/plan") checked again"
  done
}

merge(){
  local why= n head f into c files merged=()
  if [ "${1:-}" = --no-review ]; then
    [ $# -gt 2 ] && [ -n "${2// }" ] || die "--no-review needs a reason and a lane: lane.sh merge --no-review WHY NAME..."
    why=$2; shift 2
  fi
  [ $# -gt 0 ] || usage
  into=$(git symbolic-ref -q --short HEAD) || die "not on a branch"
  [ -z "$(git status --porcelain --untracked-files=no)" ] || die "uncommitted changes in this checkout: commit or stash them first"
  for n in "$@"; do # check every lane before merging any
    lane_dir "$n"
    [ -z "$(git -C "$root/$n/tree" status --porcelain --untracked-files=normal)" ] || die "lane $n has uncommitted work in $root/$n/tree"
    [ -z "$why" ] || continue
    head=$(git rev-parse "lane-$n"); f=$root/$n/review-${head:0:12}.md
    [ -s "$f" ] || die "lane $n: ${head:0:12} has no review. lane.sh review $n prints the reviewer's brief. Text only: lane.sh merge --no-review WHY $n"
    c=$(counts "$f") || die "lane $n: the first three lines of $f are not 擋合併 N, 應修 N, 小問題 N (one per line)"
    [ "${c%% *}" = 0 ] || die "lane $n: $f has 擋合併 ${c%% *}. Send a fixer into $root/$n/tree, then lane.sh review $n again"
  done
  for n in "$@"; do
    head=$(git rev-parse "lane-$n")
    if ! msg=$(git merge --no-ff --no-edit -m "Merge lane-$n" "lane-$n" 2>&1); then
      files=$(git diff --name-only --diff-filter=U)
      git merge --abort 2>/dev/null || git reset -q --merge
      [ -n "$files" ] || die "lane $n: git merge failed without a conflict, nothing merged: $(printf %s "$msg" | tail -3)"
      echo "lane $n conflicts with $into, so it is not merged:"; printf '%s\n' "$files" | sed 's/^/  /'
      echo "Do not resolve it here. Send an agent into $root/$n/tree: git merge $into, resolve, run the checks, commit. Then lane.sh review $n and merge again."
      [ ${#merged[@]} = 0 ] || echo "merged before it: ${merged[*]}; next: lane.sh rm ${merged[*]}"
      return 1
    fi
    [ -z "$why" ] || echo "$(date -u +%FT%TZ) $n ${head:0:12} into $into without review: $why" >> "$root/unreviewed.log"
    merged+=("$n")
    echo "merged $n into $into ($(git rev-parse --short HEAD))"
  done
  echo "next: run the project's checks, then lane.sh rm $*"
}

status(){
  local tree n base head ahead state ask c f out=$root/status.md
  [ $# = 0 ] || usage
  mkdir -p "$root"
  { echo "lanes of $repo, $(date '+%F %H:%M'), checked out here: $(git symbolic-ref -q --short HEAD || git rev-parse --short HEAD)"
    for tree in "$root"/*/tree; do
      [ -d "$tree" ] || continue
      n=$(basename "$(dirname "$tree")"); base=$(cat "$root/$n/base"); head=$(git rev-parse "lane-$n")
      ahead=$(git rev-list --count "$base..$head"); f=$root/$n/review-${head:0:12}.md
      if [ "$ahead" = 0 ]; then state="no commit yet"
      elif git merge-base --is-ancestor "$head" HEAD; then state="merged: lane.sh rm $n"
      elif [ -s "$f" ] && c=$(counts "$f"); then
        if [ "${c%% *}" = 0 ]; then state="reviewed, 擋合併 0: lane.sh merge $n"; else state="擋合併 ${c%% *}: a fixer, then lane.sh review $n"; fi
      else state="needs review: lane.sh review $n"; fi
      [ -z "$(git -C "$tree" status --porcelain --untracked-files=normal)" ] || state="$state; uncommitted work"
      printf '%-16s %s %2d commit(s)  %s\n' "$n" "${head:0:9}" "$ahead" "$state"
      ask=$(grep -m1 -E '決定' "$root/$n/handback.md" 2>/dev/null | cut -c1-120) || ask=
      [ -z "$ask" ] || echo "    $ask"
      [ ! -s "$root/$n/report.md" ] || echo "    report: $root/$n/report.md"
    done
    c=$(overlap) || { echo "changed by two or more lanes:"; printf '%s\n' "$c" | sed 's/^/  /'; }
    [ ! -s "$root/unreviewed.log" ] || { echo "merged without review:"; sed 's/^/  /' "$root/unreviewed.log"; }
  } | tee "$out"
  echo "saved to $out: a new conversation continues from this file"
}

case ${1:-} in new) shift; new "$@" ;; review) shift; review "$@" ;; merge) shift; merge "$@" ;; status) shift; status "$@" ;; rm) shift; remove "$@" ;; overlap) shift; overlap "$@" ;; *) usage ;; esac
