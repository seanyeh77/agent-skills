#!/usr/bin/env python3
"""Cuts plans into one list of groups, one agent each, by what each task needs and the files it changes, not by feel.

    plan_slice.py PLAN.md... [--max 3] [--out DIR]

Give all plans of the project at once, the most important first. Reads every "### Task N" section: the backticked paths on its Create:, Modify:
and Test: lines (under **Files:**; {a,b} is expanded, a short path after a full one is taken as inside the same package) and its line
"- Needs: Task 3, api#18" (or 需要：), the tasks whose result it cannot do without, api#18 being Task 18 of the one given plan with "api" in its
file name; "none" or 無 when there is none. Notes in brackets are dropped. The line "- Consumes:" is read too: a task with no Needs line waits
for the tasks named there; one with Needs must wait for each or name it in a note, as in "- Needs: Task 1 (Task 6: a stand-in will do)", else nothing is cut.
  - 等：<what>                     in a task: it cannot begin before something outside the plans is there (a decision, a release); delete it then
  - 實跑：`command` → <prints>    in a task: it ends in the real program (or Real run:). Nothing is cut when no group that can start at once has one
Lines before the first task: 能用：<name>，Task 1–6 (a thing the user can try; one line each, the first wanted first), 第一版：Task 7、8 (what the
first usable version needs), 已完成：Task 1–3 (left out).
Tasks that wait for each other (a need, or the same file) share a group, at most --max of one plan; unrelated tasks do not. Not mixed: the
first version with the rest, two usable things, a task with 等. Order: the first version, the plans as given, the usable things as written,
then what the longest chain hangs on. A free place takes the first group that can start: lane.sh review, merge and status say which.
--out DIR writes one file per group (01-task-7-8.md, ...): its plan up to the first task, then the group's tasks.
Exit code 1 when a plan has no tasks, a line cannot be read, names no task or goes round in a circle, or a task uses one it does not wait for.
"""
import argparse, contextlib, glob, os, re, shlex, subprocess, sys

TASK = re.compile(r"(?m)^###\s+Task\s+([0-9A-Za-z_]+(?:\.\d+)*|\S).*$")   # 11a or "one" is read too: tasks() stops at it
FILES = re.compile(r"(?m)^\s*[-*]\s*(Create|Modify|Test)\s*:(.*)$")
LINE = re.compile(r"(?m)^([ \t]*)[-*]\s*\**(Needs|需要|Consumes)\**\s*[:：](.*(?:\n(?!\1[-*]\s|#|\*\*|\s*$).*)*)")   # up to the next item, heading or empty line
REF = re.compile(r"Task\s*(\d+(?:\s*[、,，]\s*[1-9]\d*(?![\d.#]))*)(?:\s*[–—-]\s*(\d+))?|([\w.-]+)#(\d+)")   # not the 05 of "Task 3、05 的 x"
RUN = re.compile(r"(?m)^\s*[-*]\s*\**(?:實跑|Real run)\**\s*[:：]\**\s*`[^`\n]+`[^\n]*?(?:→|->)[ \t]*\S")
HOLD = re.compile(r"(?m)^\s*[-*]\s*\**等\**\s*[:：]\**\s*(\S.*)$")
HEAD = r"(?m)^\s*(?:[-*]\s*)?\**%s\**\s*[:：]\**(.*)$"
FENCE = re.compile(r"(?ms)^\s*(```|~~~).*?^\s*\1")   # an example in a block of code says nothing about this plan
NOTE = re.compile(r"[（(][^（）()]*[）)]")


def braces(p):
    """`a/{b,c}.ts` -> [a/b.ts, a/c.ts], several braces too."""
    m = re.search(r"\{([^{}]*)\}", p)
    if not m:
        return [p]
    return [q for part in m[1].split(",") for q in braces(p[:m.start()] + part.strip() + p[m.end():])]


INSIDE = ("src", "test", "tests", "__tests__", "lib", "scripts", "bin")   # folders a short path starts with


def resolve(p, full):
    """A short path joined to the package of FULL, the last full path of the task."""
    if not full:
        return p
    dirs, first = full.split("/")[:-1], p.split("/")[0]
    if "/" not in p:
        return "/".join(dirs + [p])
    if first in dirs:
        return "/".join(dirs[:dirs.index(first)] + p.split("/"))
    if first in INSIDE:
        package = next((i for i, d in enumerate(dirs) if d in INSIDE), len(dirs))
        return "/".join(dirs[:package] + p.split("/"))
    return p


def bare(line):
    while NOTE.search(line):
        line = NOTE.sub("", line)
    return line


def files_of(body):
    """{path: "create" or "modify"}; a file both created and changed in one task counts as created."""
    found, full = {}, None
    for kind, line in FILES.findall(body):
        for raw in re.findall(r"`([^`]+)`", bare(line)):
            raw = re.sub(r":[\d,-]+$", "", raw.strip())
            raw = raw[2:] if raw.startswith("./") else raw
            if re.search(r"[\s=]", raw) or "/" not in raw and not re.search(r"\.[A-Za-z0-9]+$", raw):   # no path
                continue
            for p in braces(raw):
                q = resolve(p, full)
                if q == p and "/" in p:
                    full = p
                if found.get(q) != "create":
                    found[q] = "modify" if kind == "Modify" else "create"
    return found


def tasks(text):
    """(text before the first task, [(name, text, {path: kind}, has a Files line)])."""
    found = list(TASK.finditer(text))
    out = []
    names = [m[1] for m in found]
    if len(set(names)) < len(names) or not all(n.isdigit() for n in names):
        sys.exit("### Task headings need a number each, used once: " + ", ".join(sorted(n for n in names if names.count(n) > 1 or not n.isdigit())))
    for i, m in enumerate(found):
        end = found[i + 1].start() if i + 1 < len(found) else len(text)
        after = re.compile(r"(?m)^#{1,3}\s").search(text, m.end(), end)   # a heading that is not part of the task
        body = text[m.start():after.start() if after else end]
        out.append(("Task " + m[1], body.rstrip() + "\n", files_of(body), bool(FILES.search(body))))
    return text[:found[0].start()] if found else text, out


def overlap(xs, ys):
    """Two tasks touch the same file, or one names a folder (no extension) the other has a file in."""
    def under(p, q):
        d = q.rstrip("/")
        return p == q or ("." not in d.rsplit("/", 1)[-1] and p.startswith(d + "/"))
    return any(under(x, y) or under(y, x) for x in xs for y in ys)


def plans_of(word, label, labels):
    """The plan a task is in: this one without a word, else the plans called WORD or, with none, having it in the name."""
    return [label] if not word else [l for l in labels if l == word + "#"] or [l for l in labels if word in l]


def named(text, label, labels):
    """Every task a text names, anywhere in it: Task 3, Task 3、4, Task 3–5, api#18. A plan that was not given names none."""
    found = set()
    for own, to, plan, n in REF.findall(text):
        nums = [int(x) for x in re.findall(r"\d+", own or n)]
        plans = plans_of(plan, label, labels)
        found |= {plans[0] + str(x) for x in nums + list(range(nums[-1], int(to or 0) + 1)) if len(plans) == 1}
    return found


def needs_of(body, label, labels):
    """The names of the tasks on the Needs lines, or None without such a line."""
    lines = [bare(l).replace("`", "") for _, k, l in LINE.findall(body) if k != "Consumes"]
    found = set()
    for word in (w.strip(" \t.。-*") for l in lines for w in re.split(r"[,，、;；\n]", l)):
        m = re.fullmatch(r"(?:Task\s*|([\w.-]+)#)(\d+)", word)
        plans = plans_of(m and m[1], label, labels)
        if m and len(plans) == 1:
            found.add(plans[0] + m[2])
        elif word not in ("", "none", "無") or any(l.strip()[-1:] in ("", *",，、;；") for l in lines):
            sys.exit("Needs: cannot read \"%s\" (write Task 3, or api#18 for Task 18 of the one plan with api in its name, or none)" % word)
    return found if lines else None


def way(waits, a, b):
    """[a, ..., b], each waiting for the next, or None when a does not wait for b, directly or through others."""
    paths, seen = [[a]], set()
    while paths:
        path = paths.pop()
        for n in sorted(waits.get(path[-1], ())):
            if n == b:
                return path + [n]
            if n not in seen:
                seen.add(n)
                paths.append(path + [n])


def order(items, needs, strict=True):
    """{task: the tasks it waits for}: what it needs, and the earlier tasks it shares files with unless they wait for it."""
    waits = {t["name"]: set(needs[t["name"]]) for t in items}
    for name in waits:
        for n in waits[name] - set(waits) if strict else ():
            sys.exit("%s needs %s (Needs, or Consumes without a Needs line), which is in none of these plans" % (name, n))
    circles = {frozenset(w): " > ".join(reversed(w)) for w in (way(waits, n, n) for n in reversed(list(waits))) if w}   # named from its first task
    if circles:
        sys.exit("tasks that wait for themselves: %s\n  from Consumes: give one task of each circle a Needs line that says which it really waits for"
                 % "; ".join(sorted(circles.values())))
    for i, t in enumerate(items):
        for e in items[:i]:
            blind = t["plan"] == e["plan"] and not (t["files"] and e["files"])
            if (blind or overlap(e["files"], t["files"])) and not way(waits, e["name"], t["name"]):
                waits[t["name"]].add(e["name"])
    return waits


def cut(items, waits, done, most):
    """The list: [[name]], first the most wanted. A group begins with a task that waits only for DONE and groups before it; then comes what waits
    for one of the group (in a plan with 能用: with what that one still needs itself). So no two groups wait for each other. What can never begin is left out."""
    at, seen, out, done = {t["name"]: t for t in items}, {}, [], set(done)
    behind = {n: [m for m in at if n in waits[m]] for n in at}
    def rank(n):   # as wanted as what waits for it, and how long a chain does
        if n not in seen:
            t, later = at[n], [(m, rank(m)) for m in behind[n] if m not in done]
            seen[n] = (min([t["late"]] + [r[0] for _, r in later]), t["order"], min([t["use"]] + [r[2] for m, r in later if at[m]["plan"] == t["plan"]]),
                       -1 + min([0] + [r[3] for _, r in later]), list(at).index(n))
        return seen[n]
    def bring(n, group):   # n after all it still waits for, or None when that is something else
        got = []
        for m in [*sorted(m for m in waits[n] if m not in done and m not in group), n]:
            if m not in at or at[m]["hold"] or rank(m)[:3] != rank(group[0])[:3]:
                return None
            more = bring(m, group + got) if m != n else [n]
            if more is None:
                return None
            got += more
        return got
    while True:
        free = [n for n in at if n not in done and waits[n] <= done]
        if not free:
            for n in seen:
                at[n]["late"] = seen[n][0]   # what the first version needs is of it
            return out
        group = [min(free, key=rank)]
        while not at[group[0]]["hold"]:
            more = [b for n in at if n not in done and n not in group and waits[n] & set(group) for b in [bring(n, group)] if b and len(group) + len(b) <= most and (len(b) == 1 or at[n]["things"])]
            if not more:
                break
            group += min(more, key=lambda b: (len(b), rank(b[-1])))
        out.append(group)
        done |= set(group)


def load(paths, strict=True):
    """(labels, {label: text before the first task}, items, needs, uses, said, done). Not STRICT (a hint): a line it cannot read only keeps its task back."""
    stems = [os.path.splitext(os.path.basename(p))[0] for p in paths]
    same = next((i for i, c in enumerate(zip(*stems)) if len(set(c)) > 1), 0)   # 2026-01-01-app-06-api, ...-07-web: 06-api, 07-web
    start = len(re.sub(r"[^-_.]*$", "", stems[0][:same]))
    labels = ["Task "] if len(stems) == 1 else [s[start:] + "#" for s in stems]
    if len(set(labels)) < len(labels):
        sys.exit("two plans with the same file name")
    heads, items, needs, uses, said, done = {}, [], {}, {}, {}, set()
    for i, (path, label) in enumerate(zip(paths, labels)):
        with open(path, encoding="utf-8") as f:
            heads[label], found = tasks(f.read())
        if not found and strict:
            sys.exit("%s: no \"### Task N\" sections" % path)
        head, known = FENCE.sub("", heads[label]), {label + t[0].split()[1] for t in found}
        first, ready, *things = [named(" ".join(re.findall(HEAD % k, head)), label, labels) for k in ("第一版", "已完成")] + [named(x, label, labels) for x in re.findall(HEAD % "能用", head)]
        wrong = [n for n in set().union(first, ready, *things) if n.startswith(label) and n not in known]
        if strict and (wrong or not all(things) or not first and re.search(HEAD % "第一版", head)):
            sys.exit("%s: 能用, 第一版 or 已完成 names no task of it: %s" % (path, ", ".join(sorted(wrong)) or "write Task 3, Task 3、4 or Task 3–5"))
        done |= ready
        for name, body, files, has in found:
            name, lines, clean = label + name.split()[1], LINE.findall(body), FENCE.sub("", body)
            hold = HOLD.search(clean)
            items.append({"name": name, "plan": label, "order": i, "path": path, "body": body, "files": files if has else {}, "run": bool(RUN.search(clean)), "hold": hold and hold[1].strip(),
                          "late": name not in first, "things": len(things), "use": next((k for k, x in enumerate(things) if name in x), len(things))})
            try:
                needs[name] = needs_of(body, label, labels)
            except SystemExit:
                if strict:
                    raise
                needs[name] = {"?"}
            uses[name] = named(" ".join(l for _, k, l in lines if k == "Consumes"), label, labels) - {name}
            said[name] = named(" ".join(l for _, k, l in lines if k != "Consumes"), label, labels)
    return labels, heads, items, needs, uses, said, done


def beside(paths, root, branch, places, here, lanes, touched, most):
    """For lane.sh: prints the first groups that can start now. ROOT: the folder of the lanes; HERE: this checkout; LANES: {name: commit} of all there are; TOUCHED: [(file,
    lane)]. The name of a lane says which tasks of its plan it does: task-3, or x-task-3-4 for two."""
    def read(*path):
        with contextlib.suppress(OSError), open(os.path.join(root, *path), encoding="utf-8") as f:
            return f.read().strip()
        return ""
    git = lambda *a: subprocess.run(["git", "-C", here, *a], capture_output=True, text=True, check=True).stdout
    trees = sorted(map(os.path.realpath, re.findall(r"(?m)^worktree (.*)$", git("worktree", "list", "--porcelain"))), key=len, reverse=True)   # one can be in another
    tops = re.compile("(%s/[^/]+/tree|%s)/" % (re.escape(os.path.realpath(root)), "|".join(map(re.escape, trees))))
    def key(path):   # the same plan in another worktree is the same plan
        m = tops.match(os.path.realpath(path))
        return os.path.realpath(path)[m.end() if m else 0:]
    paths = {key(p): p for p in paths if os.path.isfile(p) and tasks(open(p, encoding="utf-8").read())[1]}
    if not paths:
        return
    labels, _, items, needs, uses, _, done = load(list(paths.values()), False)
    waits, label = order(items, {n: uses[n] if needs[n] is None else needs[n] for n in needs}, False), dict(zip(paths, labels))
    def does(lane, path):
        return {label[key(path)] + n for n in re.findall(r"\d+", (re.search(r"(?:^|-)task-\d+(-\d+)*$", lane) or [""])[0])} if key(path) in label else set()
    log = [line.split(" ", 5) for line in read("merges.log").splitlines()]
    here_in = set(git("rev-list", branch).split())
    done = done.union(*(does(x[2], x[5]) for x in log if len(x) == 6 and x[1] in here_in))
    away = set().union(*(does(x[2], x[5]) for x in log if len(x) == 6)) - done   # merged, but into another branch: not here yet
    lanes = {n: c for n, c in lanes.items() if [n, c[:12]] not in [x[2:4] for x in log]}
    mine = {n: does(n, read(n, "plan")) - done for n in lanes}
    owner = {t: n for n in lanes for t in mine[n]}
    seen = {n: any(map(os.path.getsize, glob.glob(glob.escape(root + "/" + n) + "/review-*.md"))) for n in lanes}
    passed = {n for n, c in lanes.items() if re.match(r"擋合併[:：]? *0+ *\n應修[:：]? *0+ *(\n|$)", read(n, "review-%s.md" % c[:12])) and (not os.path.exists("%s/%s/high" % (root, n)) or re.match(r"(?:.*\n){3}放錯[:：]? *\d+/0*([3-9]|[1-9]\d+) *(\n|$)", read(n, "review-%s.md" % c[:12])))}
    changes = {n: [f for f, l in touched if l == n] + [f for t in items if t["name"] in mine[n] for f in t["files"]] for n in lanes}
    def under(ts):   # the lanes with what these tasks wait for, directly or not
        found, todo = set(), [t for n in ts for t in waits.get(n, ()) if t not in ts]
        while todo:
            lane = owner.get(todo.pop())
            if lane and lane not in found:
                found.add(lane)
                todo += [t for n in mine[lane] for t in waits.get(n, ())]
        return found
    at, can, stay = {t["name"]: t for t in items}, [], []
    plain = [re.sub(r"[^A-Za-z0-9]+", "-", l).strip("-") for l in labels]
    prefix = {l: "" if len(labels) == 1 else (p if p and plain.count(p) == 1 else "p%d" % i) + "-" for i, (l, p) in enumerate(zip(labels, plain), 1)}
    room = places - sum(n not in passed and not read(n, "waiting") for n in lanes)
    for group in cut(items, waits, done | away | set(owner), most):
        need, below, files = set().union(*(waits[t] for t in group)) - set(group) - done, under(group), [f for t in group for f in at[t]["files"]]
        base = branch if not below else next((lanes[n][:12] for n in sorted(below) if below <= under(mine[n]) | {n}), None)
        others = [n for n in lanes if overlap(files, changes[n]) and not (n in passed and n in below)]
        why = ("waits for " + at[group[0]]["hold"] if at[group[0]]["hold"] else "no Files written" if not all(at[t]["files"] for t in group)
               else "waits for " + ", ".join(t + " (merged into another branch)" * (t in away) for t in sorted(need - set(owner))) if need - set(owner)
               else "waits until these are in review: " + ", ".join(sorted(late)) if (late := [n for n in below if not seen[n] and not os.path.exists("%s/%s/handed" % (root, n))])
               else "waits for the review of all but one of: " + ", ".join(sorted(n for n in below if not seen[n])) if sum(not seen[n] for n in below) > 1
               else "waits until one of these is merged: %s" % ", ".join(sorted(below)) if not base else "changes a file that %s changes" % ", ".join(others) if others
               else "" if len(can) < room else "waits for a free place")
        if why:
            stay.append("  %s: %s" % (", ".join(group), why))
            continue
        command = [os.path.join(os.path.dirname(os.path.abspath(__file__)), "lane.sh"), "new", "--plan", at[group[0]]["path"], base, prefix[at[group[0]]["plan"]] + "task-" + "-".join(re.split(r"[ #]", t)[-1] for t in group)]
        can.append("  %s\n    %s" % ("; ".join(at[t]["body"].splitlines()[0].lstrip("# ") for t in group), " ".join(map(shlex.quote, command))))
    print("can start now, in this order (places %d, free %d):\n%s" % (places, max(room, 0), "\n".join(can)) if can else "nothing in the plans can start now (places %d, free %d)%s" % (places, max(room, 0), "\n" + "\n".join(stay) if stay else ""))
    if any(not mine[n] and key(read(n, "plan")) in label for n in lanes):
        print("  lanes whose task is not known: %s (a name like task-3 tells it)" % ", ".join(n for n in lanes if not mine[n] and key(read(n, "plan")) in label))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("plans", nargs="+", metavar="PLAN")
    ap.add_argument("--max", type=int, default=3, choices=range(1, 100), metavar="N")
    ap.add_argument("--out")
    ap.add_argument("--next", nargs="+", help=argparse.SUPPRESS)   # lane.sh: ROOT BRANCH PLACES CHECKOUT NAME=COMMIT..., the touched files on stdin
    a = ap.parse_args()
    if a.next:
        return beside(a.plans, *a.next[:2], int(a.next[2]), a.next[3], dict(x.split("=") for x in a.next[4:]), [line.rstrip("\n").split("\t") for line in sys.stdin], a.max)
    labels, heads, items, needs, uses, said, done = load(a.plans)
    users = {}
    for t in items:
        for p, kind in t["files"].items():
            users.setdefault(p, []).append((t["name"], kind))
    shared = {p: u for p, u in users.items() if len(u) > 1}
    print("files changed by two or more tasks:" + ("" if shared else " none"))
    for p in sorted(shared):
        print("  %s: %s" % (p, ", ".join("%s (%s)" % u for u in shared[p])))
    for line, names, why in (("Files", [t["name"] for t in items if not t["files"]], "they could change anything: each waits for all before it in its plan and holds up all after it: give it Files first"),
                             ("Needs", [n for n in needs if needs[n] is None], "they wait for the tasks their Consumes line names and for shared files: any other result they use is not seen")):
        print("tasks without %s: %s" % (line, ", ".join(names) + "\n  " + why if names else "none"))
    waits = order(items, {n: uses[n] if needs[n] is None else needs[n] for n in needs})
    missing = ["%s uses %s" % (n, u) for n in needs for u in sorted(uses[n] - said[n]) if not way(waits, n, u)]
    if missing:
        print("used (Consumes) but not waited for: %s\n  two agents would do them at the same time. Add it to Needs, or name it in a note on the Needs line when a\n"
              "  stand-in will do: - Needs: Task 1 (Task 6: stand-in). Nothing is cut until then." % "; ".join(missing))
        return 1
    at, long = {t["name"]: t for t in items if t["name"] not in done}, {}
    def chain(n):
        if n not in long:
            long[n] = max((chain(m) for m in sorted(waits[n]) if m in at), key=len, default=[]) + [n]
        return long[n]
    longest = max(map(chain, at), key=len, default=[])
    print("longest chain: %d of %d tasks: %s" % (len(longest), len(at), " > ".join(longest)))
    print("  however many agents, it takes the time of these one after another: ask of each > whether it is real")
    groups = cut(items, waits, done, a.max)
    now = [g for g in groups if not at[g[0]]["hold"] and set().union(*(waits[t] for t in g)) <= done | set(g)]
    if groups and not any(at[t]["run"] for g in now for t in g):
        sys.exit("no real run in the groups that can start at once (%s): nothing is cut. Cut the plan along one path that runs, however thin, not by part, and end\n  a task there with: - 實跑：`command` → what it prints (the real program, not a test).\n  Nothing to run at all (documents only): do not cut it, lane.sh new --no-plan WHY" % ("; ".join(", ".join(g) for g in now) or "none"))
    if not all(re.search(r"(?m)^\s*(?:[-*]\s*)?\**額度到上限\**[ \t]*[:：]\**[ \t]*(繼續|關鍵路徑|等重置)[ \t]*(?:[（(。].*)?$", FENCE.sub("", h)) for h in heads.values()):   # hooks/dispatch_guard.py reads it
        print("no line 額度到上限：繼續, 關鍵路徑 or 等重置 before the first task: ask with the design; without it the work waits for the reset from 97% on")
    print("the list, a group for one agent each; a free place takes the first that can start:")
    if a.out:
        os.makedirs(a.out, exist_ok=True)
    for i, g in enumerate(groups, 1):
        after = [t["name"] for t in items if t["name"] in set().union(*(waits[n] for n in g)) - set(g) - done]
        print("%2d. %s%s%s" % (i, ", ".join(g), "" if at[g[0]]["late"] else "  [first version]", "  [now]" if g in now else ""))
        for what in ["after: " + ", ".join(after)] * bool(after) + ["waits for: %s" % at[g[0]]["hold"]] * bool(at[g[0]]["hold"]):
            print("    " + what)
        if a.out:
            with open(os.path.join(a.out, "%02d-%s.md" % (i, "-".join(re.sub(r"[^\w.]+", "-", n if k == 0 else re.split(r"[ #]", n)[-1]).lower() for k, n in enumerate(g)))), "w", encoding="utf-8") as f:
                f.write(heads[at[g[0]]["plan"]].rstrip() + "\n\n" + "\n".join(at[t]["body"] for t in g))
    return print("start a group as soon as what it waits for is handed in for review (at most one of them not reviewed yet), not when it is merged") or 0


if __name__ == "__main__":
    sys.exit(main())
