#!/usr/bin/env bash
# One private lane per agent: worktree, branch, temp folder, port. Run it inside the git repository.
#   lane.sh new --plan FILE|--no-plan WHY [--copy PATH]... [--shared-ok WHY] BASE NAME...   prints one block per agent to paste into its brief
#   lane.sh rm NAME...                          removes lanes whose work is committed and merged (their reports to archive/), refuses the others
#   lane.sh overlap                             files that two or more lanes change (exit 1), committed or not; silent if none
#   lane.sh review NAME...                      prints the block for a reviewer's brief: the diff since the last review, the review file
#   lane.sh review --plan FILE NAME             prints the block for a review of a plan before any lane (read only), its report file
#   lane.sh merge [--no-review WHY] [--no-check WHY] NAME...   merges here: a head whose review says 擋合併 0 and whose check passes; undoes a conflict
#   lane.sh status                              one line per lane with the next command, overlaps, merges without review or by hand; saved as status.md
#   lane.sh decide TITLE [--affects PATH...] | --print FILE...   makes the decision file <decisions>/<slug>.md (待決定), prints its path, commits nothing | prints the 決定單 of the files, or exits 1 naming the empty fields
#   lane.sh retro                               writes retro/facts.md (retro_facts.py), prints the block and the line to start the retro agent
# --copy takes an ignored file or folder of this checkout along, such as node_modules. A real copy: a link is not matched
# by the pattern "node_modules/". Do not copy a Python venv, it contains its own path.
# Each block names a report file in the lane folder: the agent writes its hand-back there too, so it survives a stalled session.
# --plan names the plan. It must have a section 驗收題目 or Review Focus (the questions the review will ask, written before the work) with
# at least one item: every block then tells its agent to answer them, so the implementer and the reviewer get the same.
# Without a plan, new needs --no-plan WHY (kept in unreviewed.log).
# A review file is review-<first 12 characters of the commit reviewed>.md in the lane folder, and its first three lines are
# 擋合併 N / 應修 N / 小問題 N, one per line in this order. A new commit in the lane needs a new review, so a fix is reviewed again.
# dev.json at the top of this checkout (every key may be left out): "check" is run by merge in the lane's worktree before
# anything is merged, and a pass is kept as check-<head>.ok, so the same head is not checked twice; "lane_setup" is run by
# new in every new worktree at once, then "lane_probe" once in the first (are the tools there?): if one fails, new removes
# every lane it made and prints no block; "decisions" is the
# folder of decision files (docs/decisions). A decision file: line 1 待決定, 已決定：<the choice> or 已實作 <commit>; line 2
# affects: ...; then the situation, the options, why. "new" lists the 已決定 ones in each block and in <lane>/decisions.
# The same file in a merge conflict twice writes conflict-stop: "new" refuses until --shared-ok WHY (kept in unreviewed.log).
# Merges by lane.sh are kept in merges.log; status names the merges of a lane branch made since then without it.
# "new" names the lanes folder in the repository's git folder (lean-dev-flow-lanes): the plugin's hook finds the lanes there.
# Lanes are in ${LANE_ROOT:-~/.cache/lanes}, outside the session's shared temp folder. Ports start at ${LANE_PORT:-4300}.
# rm keeps report.md, handback.md, review-*.md and check-*.ok of a lane it removes in archive/<name>-<YYYYmmdd-HHMMSS>/
# (times kept), so a retro still reads them. retro gives retro_facts.py --since: the time of the last retro (retro/last,
# written when retro ends), else $root/since; and with --lanes the lanes folders of the other repositories in the same
# LANE_ROOT (retro_facts.py lists only those where something moved since then).
# No lane is named like what lane.sh keeps in the lanes folder (archive, retro, since, ...: the list is in bad_name);
# new, rm and every command that takes a lane name refuse them.
# Trust: an agent can write in its lane folder, so it could write a review file or a check-<head>.ok itself. lane.sh trusts
# them: the agents are helpers that make mistakes, not adversaries; these files catch mistakes, they do not stop an attack.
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

decisions_dir(){ # the decisions folder, relative to the top of the checkout
  local d st=0
  d=$(devjson decisions) || st=$?
  [ "$st" -le 1 ] || exit 1
  [ "$st" = 0 ] || d=docs/decisions
  d=${d%/}
  case /$d/ in //*|*/../*|*/./*) die "dev.json: \"decisions\" $d: a folder inside the repository" ;; esac
  echo "$d"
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

decide(){
  local title= affects=() dir
  if [ "${1:-}" = --print ]; then # 從決定檔印出決定單；任何一檔缺欄位或欄位是空的就什麼都不印、exit 1
    shift; [ $# -gt 0 ] || usage
    python3 -I -c '
import re, sys
FIELDS = ("情況", "選項", "建議", "不決定的話", "同意後我會做到")
HEAD = re.compile(r"^(#{1,6})\s+(.*?)\s*[：:]?\s*$")
bad, items = [], []
for path in sys.argv[1:]:
    try:
        with open(path, encoding="utf-8") as f:
            lines = re.sub(r"(?s)<!--.*?-->", "", f.read()).splitlines()
    except (OSError, UnicodeError) as e:
        bad.append("%s: cannot read (%s)" % (path, e))
        continue
    title, parts, cur, why = None, {}, None, []
    for line in lines[2:]:                       # 第 1、2 行是狀態與 affects
        h = HEAD.match(line)
        if h and len(h[1]) == 1 and title is None and cur is None:
            title = h[2]
        elif h and len(h[1]) == 2:
            cur = h[2]
            if cur in parts:
                why.append("「%s」出現兩次" % cur)
            parts[cur] = []
        elif cur is not None:
            parts[cur].append(line.rstrip())
    text = {k: "\n".join(v).strip("\n") for k, v in parts.items()}
    if not title:
        why.append("沒有標題（第 3 行 # 標題）")
    empty = [k for k in FIELDS if not text.get(k, "").strip()]
    if empty:
        why.append("缺少或空白的段落：" + "、".join(empty))
    if why:
        bad.append("%s: %s" % (path, "；".join(why)))
    else:
        items.append((title, text))
if bad:
    sys.exit("lane.sh decide --print: 不印半張決定單。\n" + "\n".join("  " + b for b in bad))

def field(label, text):                          # 一段多行：第一行接在標籤後，其他行縮排兩格
    first, *rest = [l for l in text.splitlines() if l.strip()]
    return ["- %s：%s" % (label, first.strip())] + ["  " + l.strip() for l in rest]

def options(text):                               # 一行一個選項；已經是清單的照原樣
    out = []
    for l in text.splitlines():
        if not l.strip():
            continue
        out.append(l.rstrip() if re.match(r"\s*[-*+]\s", l) or l.startswith((" ", "\t")) else "- " + l.strip())
    return out

out = ["## 需要你決定：%d 件" % len(items)]
for i, (title, t) in enumerate(items, 1):
    out += ["**%d. %s**" % (i, title)] + field("你會遇到的情況", t["情況"]) + options(t["選項"]) \
        + field("我的建議", t["建議"]) + field("不決定的話", t["不決定的話"]) + [""]
scopes = [" ".join(l.strip() for l in t["同意後我會做到"].splitlines() if l.strip()) for _, t in items]
if len(set(scopes)) == 1:
    out.append("同意後我會做到：" + scopes[0])
else:
    out += ["同意第 %d 件後我會做到：%s" % (i, s) for i, s in enumerate(scopes, 1)]
out.append("全部照建議就回「照建議」。")
print("\n".join(out))' "$@"
    return
  fi
  while [ $# -gt 0 ]; do
    case $1 in
      --affects) shift; [ $# -gt 0 ] || usage; while [ $# -gt 0 ] && [ "$1" != --affects ]; do affects+=("$1"); shift; done ;;
      *) [ -z "$title" ] || usage; title=$1; shift ;;
    esac
  done
  [ -n "${title// }" ] || usage
  dir=$(decisions_dir)
  # 新檔帶齊決定單的段落（references/acceptance.md「決定檔」）；<!-- --> 是填寫提示，--print 不算內容
  python3 -I -c '
import os, re, sys
top, folder, title, *affects = sys.argv[1:]
slug = re.sub(r"-+", "-", "".join(c if c.isalnum() else "-" for c in title)).strip("-")[:60].strip("-")
if not slug:
    sys.exit("lane.sh: the title %r has no letter, digit or CJK character to name the file" % title)
os.makedirs(os.path.join(top, folder), exist_ok=True)
path = os.path.join(top, folder, slug + ".md")
body = ("待決定\naffects: %s\n# %s\n\n"
        "## 情況\n<!-- 使用者會遇到的事，具體例子與數字；不寫程式、檔案、欄位的名稱 -->\n\n"
        "## 選項\n<!-- 一行一個：- 選項 A：<做法> → 你會看到 <結果> -->\n\n"
        "## 建議\n<!-- A，因為 <一句>。之後要改：<容易／要重算／不能> -->\n\n"
        "## 不決定的話\n<!-- 先照哪個做，哪裡會標示 -->\n\n"
        "## 同意後我會做到\n<!-- 實作、合併到本機主幹、推送、部署各做不做 -->\n\n"
        "## 決定理由\n<!-- 使用者選了之後寫；--print 不印 -->\n") % (" ".join(affects), title)
try:
    with open(path, "x", encoding="utf-8") as f:   # x: fails when it exists, also when two run at once
        f.write(body)
except FileExistsError:
    sys.exit("lane.sh: %s exists already: open it, or another title (no number is added)" % path)
print(path)' "$repo" "$dir" "$title" ${affects[@]+"${affects[@]}"}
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
  (cd "$root/$1/tree" && TMPDIR=$root/$1/tmp exec bash -c "$2") < /dev/null > "$3" 2>&1
}

failed(){ # $1 failed: its command $2, the end of the output $3
  { echo "lane.sh: $1 failed: $2"; echo "  the last 20 lines of its output:"; tail -n 20 "$3" | sed 's/^/    /'; } >&2
}

bad_name(){ # why $1 cannot name a lane (prints it, exit 0), else exit 1. The one list of what lane.sh keeps in $root
  # without a dot: a lane of that name would share its folder (rm archive would delete the archive of every lane).
  [[ $1 =~ ^[A-Za-z0-9][A-Za-z0-9_-]*$ ]] || { echo "name $1: letters, digits, - and _ only"; return 0; }
  case $1 in archive|retro|since|conflict-stop|plan-review-*) echo "name $1: lane.sh uses it in the lanes folder"; return 0 ;; esac
  return 1
}

new(){
  local copies=() base n p port others plan= noplan= shared= dir list paths setup= probe= st pids=() bad= i why
  while :; do
    case ${1:-} in
      --copy) [ $# -gt 1 ] || usage; copies+=("${2%/}"); shift 2 ;;
      --plan) [ $# -gt 1 ] || usage; plan=$2; shift 2 ;;
      --no-plan) [ $# -gt 1 ] && [ -n "${2// }" ] || die "--no-plan needs a reason: lane.sh new --no-plan WHY BASE NAME..."; noplan=$2; shift 2 ;;
      --shared-ok) [ $# -gt 1 ] && [ -n "${2// }" ] || die "--shared-ok needs a reason: lane.sh new --shared-ok WHY BASE NAME..."; shared=$2; shift 2 ;;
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
  fi
  [ ! -e "$root/conflict-stop" ] || [ -n "$shared" ] || die "$(cat "$root/conflict-stop")
同一檔第二次衝突：先把它拆成一項一檔（lane.sh decide 或每項一檔），再開新 lane. To start lanes anyway: lane.sh new --shared-ok WHY ..."
  base=$(git rev-parse -q --verify "$1^{commit}") || die "no commit $1"
  shift
  dir=$(decisions_dir)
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
  for p in ${copies[@]+"${copies[@]}"}; do
    case /$p/ in //*|*/../*) die "--copy $p: a path inside the repository" ;; esac
    [ -e "$repo/$p" ] || die "--copy $p: not in $repo"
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
    for p in ${copies[@]+"${copies[@]}"}; do
      [ ! -e "$root/$n/tree/$p" ] || die "--copy $p: already in the branch"
      mkdir -p "$(dirname "$root/$n/tree/$p")"
      if [ -d "$repo/$p" ]; then mkdir "$root/$n/tree/$p"; cp -a "$repo/$p/." "$root/$n/tree/$p/"; else cp -L "$repo/$p" "$root/$n/tree/$p"; fi
    done
    [ -z "$(git -C "$root/$n/tree" status --porcelain --untracked-files=normal)" ] || die "git does not ignore what --copy brings: add it to .gitignore first"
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
    cat <<EOF
lane $n (work only here)
  worktree: $root/$n/tree
  branch:   lane-$n (commit here, do not merge or push)
  temp:     $root/$n/tmp (export TMPDIR to it, write to no shared temp folder)
  port:     $(cat "$root/$n/port")
  report:   $root/$n/report.md (write the hand-back here as well)
EOF
    echo "  waiting:  $here/bg.sh run NAME COMMAND..., then $here/bg.sh wait NAME (returns when it ends); hand back before a command of over 5 minutes"
    echo "  mutate:   python3 $(cd "$here/../templates/scripts" && pwd -P)/mutate.py --propose FILE... --base ${base:0:12} (it runs on its own copy; do not break the tree by hand: a stale .pyc or build can hide the break)"
    [ -z "$plan" ] || echo "  done:     every item under 驗收題目 or Review Focus in $plan answered with a command and its result"
    if [ -n "$setup" ]; then echo "  setup:   ran in this worktree: $setup"; else echo "  setup:   none (no lane_setup in dev.json)"; fi
    if [ -n "$probe" ]; then echo "  probe:   passed: $probe"; else echo "  probe:   none (no lane_probe in dev.json)"; fi
    if [ -z "$paths" ]; then echo "  decisions: none"
    else echo "  decisions: $(printf '%s' "$paths" | tr '\n' ' ')  (implement each; in the report name each file and say done or not done and why; set its first line to 已實作 <commit> when done)"; fi
  done
  made_trees=() made_dirs=(); trap - EXIT
  [ -z "$noplan" ] || echo "$(date -u +%FT%TZ) new $* without a plan: $noplan" >> "$root/unreviewed.log"
  if [ -e "$root/conflict-stop" ]; then
    echo "$(date -u +%FT%TZ) new $* despite conflict-stop ($(tr '\n' ' ' < "$root/conflict-stop")): $shared" >> "$root/unreviewed.log"
    rm -f "$root/conflict-stop"
  fi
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
  for f in "$root/$n"/report.md "$root/$n"/handback.md "$root/$n"/review-*.md "$root/$n"/check-*.ok; do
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

lane_dir(){ local why; ! why=$(bad_name "$1") || die "no lane $1: $why"; [ -d "$root/$1/tree" ] || die "no lane $1"; }

review(){
  local n base last head plan
  if [ "${1:-}" = --plan ]; then # a plan before any lane: nothing to diff, a report folder of its own
    [ $# = 3 ] || usage
    plan=$2 n=$3
    [[ $n =~ ^[A-Za-z0-9][A-Za-z0-9_-]*$ ]] || die "name $n: letters, digits, - and _ only"
    [ -f "$plan" ] || die "--plan $plan: no such file"
    plan=$(cd "$(dirname "$plan")" && pwd -P)/$(basename "$plan")
    mkdir -p "$root/plan-review-$n" && echo "$root" > "$common/lean-dev-flow-lanes"
    cat <<EOF
review plan $n (read only: change nothing)
  plan:     $plan
  report:   $root/plan-review-$n/review.md (first three lines: 擋合併 N, 應修 N, 小問題 N)
EOF
    return 0
  fi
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

same_tree(){ # the lane's worktree is on branch lane-$1 at commit $2, so the check runs the code that is merged
  local n=$1 head=$2 when=$3 at on
  at=$(git -C "$root/$n/tree" rev-parse -q --verify HEAD) || at=
  on=$(git -C "$root/$n/tree" symbolic-ref -q HEAD) || on="no branch"
  [ "$at" = "$head" ] && [ "$on" = "refs/heads/lane-$n" ] \
    || die "lane $n: $root/$n/tree is at ${at:0:12} on $on $when the check, not at ${head:0:12} on lane-$n, nothing merged: git -C $root/$n/tree switch lane-$n, then merge again"
}

run_check(){ # runs dev.json's check $2 in lane $1's worktree for commit $3, unless a pass of the same command for it is kept
  local n=$1 cmd=$2 head=$3 ok log
  ok=$root/$n/check-${head:0:12}.ok; log=$root/$n/check-${head:0:12}.log
  if [ -s "$ok" ] && [ "$(head -n 1 "$ok")" = "$cmd" ]; then echo "check $n ${head:0:12}: passed before ($ok)"; return 0; fi
  same_tree "$n" "$head" before
  echo "check $n ${head:0:12}: $cmd"
  if ! (cd "$root/$n/tree" && TMPDIR=$root/$n/tmp bash -c "$cmd") > "$log" 2>&1; then
    tail -n 20 "$log" | sed 's/^/  /' >&2
    die "lane $n: the check failed on ${head:0:12} (all of it: $log), nothing merged. Send a fixer into $root/$n/tree. Not code: lane.sh merge --no-check WHY $n"
  fi
  [ "$(git rev-parse "lane-$n")" = "$head" ] || die "lane $n: a commit came in while the check ran, nothing merged: lane.sh review $n, then merge again"
  same_tree "$n" "$head" after
  printf '%s\n%s\n' "$cmd" "$(date -u +%FT%TZ)" > "$ok"
}

conflicted(){ # keeps the conflicting files $3... of lane $1 at commit $2 in conflicts.log; a file that conflicted before, for
  # another lane or another commit, is printed and writes conflict-stop
  local n=$1 head=$2 p again=; shift 2
  for p in "$@"; do
    if [ -f "$root/conflicts.log" ]; then
      awk -F '\t' -v n="$n" -v h="${head:0:12}" -v p="$p" '$4 == p && !($2 == n && $3 == h) { found = 1 } END { exit !found }' "$root/conflicts.log" \
        && again+="$p"$'\n'
      awk -F '\t' -v n="$n" -v h="${head:0:12}" -v p="$p" '$4 == p && $2 == n && $3 == h { found = 1 } END { exit !found }' "$root/conflicts.log" \
        && continue
    fi
    printf '%s\t%s\t%s\t%s\n' "$(date -u +%FT%TZ)" "$n" "${head:0:12}" "$p" >> "$root/conflicts.log"
  done
  [ -n "$again" ] || return 0
  { echo "$(date -u +%FT%TZ) lane $n: the same file in a merge conflict a second time:"; printf '%s' "$again" | sed 's/^/  /'; } > "$root/conflict-stop"
  echo "同一檔第二次衝突：先把它拆成一項一檔（lane.sh decide 或每項一檔），再開新 lane:"; printf '%s' "$again" | sed 's/^/  /'
  echo "lane.sh new refuses until then (lane.sh new --shared-ok WHY to start anyway)."
}

merge(){
  local why= nocheck= n head f into c files msg check= st=0 i merged=() heads=() list=()
  while :; do
    case ${1:-} in
      --no-review) [ $# -gt 2 ] && [ -n "${2// }" ] || die "--no-review needs a reason and a lane: lane.sh merge --no-review WHY NAME..."; why=$2; shift 2 ;;
      --no-check) [ $# -gt 2 ] && [ -n "${2// }" ] || die "--no-check needs a reason and a lane: lane.sh merge --no-check WHY NAME..."; nocheck=$2; shift 2 ;;
      *) break ;;
    esac
  done
  [ $# -gt 0 ] || usage
  into=$(git symbolic-ref -q --short HEAD) || die "not on a branch"
  [ -z "$(git status --porcelain --untracked-files=no)" ] || die "uncommitted changes in this checkout: commit or stash them first"
  mkdir -p "$root"
  [ -s "$root/since" ] || date +%s > "$root/since"
  mkdir "$root/merge.lock" 2>/dev/null || die "another lane.sh merge runs now (if none does: rmdir $root/merge.lock)"
  trap 'rmdir "$root/merge.lock" 2>/dev/null' EXIT
  if [ -z "$nocheck" ]; then
    check=$(devjson check) || st=$?
    [ "$st" -le 1 ] || exit 1
    [ "$st" = 0 ] || echo "check:   none (no check in dev.json)"
  fi
  for n in "$@"; do # check every lane before merging any
    lane_dir "$n"
    [ -z "$(git -C "$root/$n/tree" status --porcelain --untracked-files=normal)" ] || die "lane $n has uncommitted work in $root/$n/tree"
    head=$(git rev-parse "lane-$n"); heads+=("$head")
    [ -z "$why" ] || continue
    f=$root/$n/review-${head:0:12}.md
    [ -s "$f" ] || die "lane $n: ${head:0:12} has no review. lane.sh review $n prints the reviewer's brief. Text only: lane.sh merge --no-review WHY $n"
    c=$(counts "$f") || die "lane $n: the first three lines of $f are not 擋合併 N, 應修 N, 小問題 N (one per line)"
    [ "${c%% *}" = 0 ] || die "lane $n: $f has 擋合併 ${c%% *}. Send a fixer into $root/$n/tree, then lane.sh review $n again"
  done
  if [ -n "$check" ]; then
    i=0; for n in "$@"; do run_check "$n" "$check" "${heads[$i]}"; i=$((i+1)); done
  fi
  i=0
  for n in "$@"; do
    head=${heads[$i]}; i=$((i+1))   # the commit reviewed and checked, even if the branch moved since
    if ! msg=$(git merge --no-ff --no-edit -m "Merge lane-$n" "$head" 2>&1); then
      files=$(git diff --name-only --diff-filter=U)
      git merge --abort 2>/dev/null || git reset -q --merge
      [ -n "$files" ] || die "lane $n: git merge failed without a conflict, nothing merged: $(printf %s "$msg" | tail -3)"
      echo "lane $n conflicts with $into, so it is not merged:"; printf '%s\n' "$files" | sed 's/^/  /'
      echo "Do not resolve it here. Send an agent into $root/$n/tree: git merge $into, resolve, run the checks, commit. Then lane.sh review $n and merge again."
      [ ${#merged[@]} = 0 ] || echo "merged before it: ${merged[*]}; next: lane.sh rm ${merged[*]}"
      list=(); while IFS= read -r f; do list+=("$f"); done <<< "$files"
      conflicted "$n" "$head" "${list[@]}"
      return 1
    fi
    if [ "$(git rev-parse -q --verify HEAD^2 2>/dev/null)" != "$head" ]; then echo "lane $n: already in $into, nothing to merge"; continue; fi
    echo "$(date -u +%FT%TZ) $(git rev-parse HEAD) $n ${head:0:12}" >> "$root/merges.log"
    [ -z "$why" ] || echo "$(date -u +%FT%TZ) $n ${head:0:12} into $into without review: $why" >> "$root/unreviewed.log"
    [ -z "$nocheck" ] || echo "$(date -u +%FT%TZ) $n ${head:0:12} into $into without check: $nocheck" >> "$root/unreviewed.log"
    merged+=("$n")
    echo "merged $n into $into ($(git rev-parse --short HEAD))"
  done
  if [ -n "$check" ]; then echo "next: lane.sh rm $*"; else echo "next: run the project's checks, then lane.sh rm $*"; fi
}

retro(){ # the facts for a retro agent, and its block
  local facts prev= f stamp now since= from d others=()
  [ $# = 0 ] || usage
  now=$(date +%s)   # written to retro/last at the end: what moves while the facts are made is in the next retro too
  # retro_facts.py is the plugin's own; run as a script, python looks for imports beside it, not in this checkout
  [ -f "$here/retro_facts.py" ] || die "$here/retro_facts.py: no such file, so no facts for a retro (this lean-dev-flow does not ship it)"
  mkdir -p "$root/retro" && echo "$root" > "$common/lean-dev-flow-lanes"
  facts=$root/retro/facts.md
  for from in "$root/retro/last" "$root/since"; do # a file that cannot be read or holds no number: the next, else all
    since=$(head -n 1 "$from" 2>/dev/null) || since=
    [[ $since =~ ^[0-9]+$ ]] && break
    [ ! -e "$from" ] || echo "lane.sh: $from holds no time, not used" >&2
    since= from=
  done
  if [ -n "$since" ]; then echo "retro: since $(date -d "@$since" '+%F %T' 2>/dev/null || date -r "$since" '+%F %T') ($from; for an earlier time, edit it)" >&2
  else echo "retro: since the start (no $root/retro/last or $root/since)" >&2; fi
  for d in "$all"/*/; do # lanes folders of other repositories in the same LANE_ROOT
    d=${d%/}
    [ "$d" != "$root" ] && [ -d "$d" ] && others+=("$d")
  done
  python3 "$here/retro_facts.py" --out "$facts" ${since:+--since "@$since"} --lanes "$root" ${others[@]+"${others[@]}"} >&2 || die "retro_facts.py failed (its output is above): no retro block"
  [ -s "$facts" ] || die "retro_facts.py wrote nothing to $facts: no retro block"
  for f in "$root"/retro/root-cause*.md; do
    if [ -f "$f" ] && { [ -z "$prev" ] || [ "$f" -nt "$prev" ]; }; then prev=$f; fi
  done
  stamp=$(date +%Y%m%d-%H%M)
  cat <<EOF | tee "$root/retro/brief-$stamp.md"
retro (read only: write nothing but the report)
  facts:    $facts (add the coordinator's observations, at most 15 lines, before dispatching)
  previous: ${prev:-none}
  report:   $root/retro/root-cause-$stamp.md
EOF
  echo "dispatch: start an agent in the background with subagent_type lean-dev-flow:retro, its brief the whole of $root/retro/brief-$stamp.md"
  echo "$now" > "$root/retro/last"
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
    c=$(by_hand); [ -z "$c" ] || { echo "merged by hand, so neither review nor check was asked for (手動合併，沒經過檢查):"; printf '%s\n' "$c" | sed 's/^/  /'; }
    c=$(git status --porcelain --untracked-files=no); [ -z "$c" ] || { echo "uncommitted changes to tracked files in this checkout (lane.sh merge refuses until they are committed):"; printf '%s\n' "$c" | sed 's/^/  /'; }
    [ ! -s "$root/conflict-stop" ] || { echo "conflict-stop (lane.sh new refuses):"; sed 's/^/  /' "$root/conflict-stop"; }
  } | tee "$out"
  echo "saved to $out: a new conversation continues from this file"
}

case ${1:-} in new) shift; new "$@" ;; decide) shift; decide "$@" ;; review) shift; review "$@" ;; retro) shift; retro "$@" ;; merge) shift; merge "$@" ;; status) shift; status "$@" ;; rm) shift; remove "$@" ;; overlap) shift; overlap "$@" ;; *) usage ;; esac
