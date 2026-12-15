#!/usr/bin/env bash
# One private lane per agent: worktree, branch, temp folder, port. Run it inside the git repository.
#   lane.sh new [--plan FILE] [--copy PATH]... BASE NAME...   prints one block per agent to paste into its brief
#   lane.sh rm NAME...                          removes lanes whose work is committed and merged, refuses the others
#   lane.sh overlap                             files that two or more lanes change (exit 1), committed or not; silent if none
# --copy takes an ignored file or folder of this checkout along, such as node_modules. A real copy: a link is not matched
# by the pattern "node_modules/". Do not copy a Python venv, it contains its own path.
# Each block names a report file in the lane folder: the agent writes its hand-back there too, so it survives a stalled session.
# --plan names the plan. It must have a section 驗收題目 or Review Focus (the questions the review will ask, written before the work) with
# at least one item: every block then tells its agent to answer them, so the implementer and the reviewer get the same.
# Lanes are in ${LANE_ROOT:-~/.cache/lanes}, outside the session's shared temp folder. Ports start at ${LANE_PORT:-4300}.
set -euo pipefail
die(){ echo "lane.sh: $*" >&2; exit 1; }
usage(){ sed -n '2,4s/^# *//p' "$0" >&2; exit 1; }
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
  if [ -z "$plan" ]; then echo "lane.sh: no --plan: the briefs do not say which questions the work must answer" >&2
  else
    [ -f "$plan" ] || die "--plan $plan: no such file"
    awk '/^#+ /{on = /驗收題目|[Aa]cceptance questions|[Rr]eview [Ff]ocus/} on && /^ *([-*] |[0-9]+[.、] )/{n++} END{exit !n}' "$plan" \
      || die "--plan $plan: no section 驗收題目 (or Review Focus) with at least one item (write the questions the review will ask first)"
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
    cat <<EOF
lane $n (work only here)
  worktree: $root/$n/tree
  branch:   lane-$n (commit here, do not merge or push)
  temp:     $root/$n/tmp (export TMPDIR to it, write to no shared temp folder)
  port:     $port
  report:   $root/$n/report.md (write the hand-back here as well)
EOF
    echo "  waiting:  $here/bg.sh run NAME COMMAND..., then $here/bg.sh wait NAME (returns when it ends); hand back before a command of over 5 minutes"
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

case ${1:-} in new) shift; new "$@" ;; rm) shift; remove "$@" ;; overlap) shift; overlap "$@" ;; *) usage ;; esac
