#!/usr/bin/env python3
"""Cuts plans into waves of tasks for agents by what each task needs and the files it changes, not by feel.

    plan_slice.py PLAN.md... [--max 3] [--out DIR]
    plan_slice.py PLAN.md --next LANES BRANCH LANE...   (lane.sh runs it: what can start beside these lanes, see beside())

Reads every "### Task N" section, the backticked paths on its Create:, Modify: and Test: lines (under **Files:**), and its
line "- Needs: Task 3, api#18" (or 需要：): the tasks whose result it cannot do without, api#18 being Task 18 of the one
given plan with "api" in its file name; "none" or 無 when there is none. Give all plans of the project at once.
It also reads the tasks named on the line "- Consumes:" (Task 3, Task 3、4, Task 3–5, api#18), so that a need written there
is not forgotten on the Needs line: a task with no Needs line waits for them; a task with one must wait for each (itself
or through others) or name it in a note there, as in "- Needs: Task 1 (Task 6: a stand-in will do)", else nothing is cut.
Notes in brackets are dropped; a short path after a full one (`src/x.ts` after `packages/a/package.json`) is taken as inside
the same package; `{a,b}` is expanded.
A task that ends in something that runs says so: "- 實跑：`command` → what it prints" (or Real run:), the real program, not a test. Without one in the first wave nothing is cut.
Prints the files that two or more tasks change (create or modify), the tasks with no Files or no Needs line, the longest
chain (the tasks that can only be done one after another), then waves: a task goes in a later wave than the tasks it
needs and than every earlier task it shares a file with (a folder counts as every file in it); a task with no Files waits
for all before it in its plan and holds up all after it. Only the tasks of one wave can be done at the same time. Each
wave is cut into groups of at most --max tasks of one plan, one per agent, with the tasks each group waits for.
--out DIR writes one file per group (wave-1-group-1.md, ...): its plan up to the first task, then the group's tasks.
Exit code 1 when a plan has no tasks, a Needs line cannot be read, names no task or goes round in a circle, a task
uses a task it does not wait for, or the first wave has no real run.
"""
import argparse, glob, os, re, shlex, subprocess, sys

TASK = re.compile(r"(?m)^###\s+Task\s+([0-9A-Za-z_]+(?:\.\d+)*|\S).*$")   # 11a or "one" is read too: tasks() stops at it
FILES = re.compile(r"(?m)^\s*[-*]\s*(Create|Modify|Test)\s*:(.*)$")
LINE = re.compile(r"(?m)^([ \t]*)[-*]\s*\**(Needs|需要|Consumes)\**\s*[:：](.*(?:\n(?!\1[-*]\s|#|\*\*|\s*$).*)*)")   # up to the next item, heading or empty line
REF = re.compile(r"Task\s*(\d+(?:\s*[、,，]\s*[1-9]\d*(?![\d.#]))*)(?:\s*[–—-]\s*(\d+))?|([\w.-]+)#(\d+)")   # not the 05 of "Task 3、05 的 x"
RUN = re.compile(r"(?m)^\s*[-*]\s*\**(?:實跑|Real run)\**\s*[:：]\**\s*`[^`\n]+`[^\n]*?(?:→|->)[ \t]*\S")
FENCE = re.compile(r"(?ms)^\s*(```|~~~).*?^\s*\1")   # an example in a block of code says nothing about this plan
NOTE = re.compile(r"[（(][^（）()]*[）)]")


def braces(p):
    """`a/{b,c}.ts` -> [a/b.ts, a/c.ts], several braces too."""
    m = re.search(r"\{([^{}]*)\}", p)
    if not m:
        return [p]
    return [q for part in m[1].split(",") for q in braces(p[:m.start()] + part.strip() + p[m.end():])]


def pathlike(p):
    return not re.search(r"[\s=]", p) and ("/" in p or bool(re.search(r"\.[A-Za-z0-9]+$", p)))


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


def plain(raw):
    """`./src/x.ts:10-40` -> src/x.ts"""
    return re.sub(r"^\./|:[\d,-]+$", "", raw.strip())


def files_of(body):
    """{path: "create" or "modify"}; a file both created and changed in one task counts as created."""
    found, full = {}, None
    for kind, line in FILES.findall(body):
        for raw in re.findall(r"`([^`]+)`", bare(line)):
            raw = plain(raw)
            if not pathlike(raw):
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
    if not found:
        return text, []
    out = []
    names = [m[1] for m in found]
    if len(set(names)) < len(names) or not all(n.isdigit() for n in names):
        sys.exit("### Task headings need a number each, used once: " + ", ".join(sorted(n for n in names if names.count(n) > 1 or not n.isdigit())))
    for i, m in enumerate(found):
        end = found[i + 1].start() if i + 1 < len(found) else len(text)
        after = re.compile(r"(?m)^#{1,3}\s").search(text, m.end(), end)   # a heading that is not part of the task
        body = text[m.start():after.start() if after else end]
        out.append(("Task " + m[1], body.rstrip() + "\n", files_of(body), bool(FILES.search(body))))
    return text[:found[0].start()], out


def overlap(xs, ys):
    """Two tasks touch the same file, or one names a folder the other has a file in."""
    def under(p, q):
        return p == q or p.startswith(q.rstrip("/") + "/")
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


def order(items, needs):
    """{task: the tasks it waits for}: what it needs, and the earlier tasks it shares files with unless they wait for it."""
    waits = {t["name"]: set(needs[t["name"]]) for t in items}
    for name in waits:
        for n in waits[name] - set(waits):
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


def load(texts):
    """(what comes before the tasks, tasks, needs, uses, said) of the plans {label: text}; needs, uses and said by name of task."""
    heads, items, needs, uses, said, labels = {}, [], {}, {}, {}, list(texts)
    for label in labels:
        heads[label], found = tasks(texts[label])
        for name, body, files, has in found:
            name = label + name.split()[1]
            items.append({"name": name, "plan": label, "body": body, "files": files if has else {}, "run": bool(RUN.search(FENCE.sub("", body)))})
            needs[name] = needs_of(body, label, labels)
            lines = LINE.findall(body)
            uses[name] = named(" ".join(l for _, k, l in lines if k == "Consumes"), label, labels) - {name}
            said[name] = named(" ".join(l for _, k, l in lines if k != "Consumes"), label, labels)
    return heads, items, needs, uses, said


def git(*a, **how):
    return subprocess.run(["git", "-c", "core.quotePath=false", *a], stdout=subprocess.PIPE, text=True, check=True, **how).stdout.splitlines()


def true(*a):
    return subprocess.run(["git", *a], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


def certain(body, files):
    """Does the task say every file it writes, each as one path? Not a name like `Makefile`, which files_of() leaves out, or `src/*.ts`."""
    lines = [re.findall(r"`([^`]+)`", bare(line)) for _, line in FILES.findall(body)]
    return bool(lines) and all(ps and all(pathlike(plain(p)) for p in ps) for ps in lines) \
        and not any(re.search(r"[*?\[\]{}]|^[/~]|\.\.", p) for p in files) and not re.search(r"(?im)^\s*[-*]\s*(Delete|Remove|Rename|Move)\s*:", body)


def near(xs, ys):
    """overlap(), and a short path is taken as any file that ends in it."""
    return overlap(xs, ys) or any(("/" + x).endswith("/" + y) or ("/" + y).endswith("/" + x) for x in xs for y in ys)


def beside(path, root, branch, waiting, changed):
    """Prints the tasks of plan PATH that can start now, while the lanes WAITING are reviewed or checked for BRANCH.
    A lane says in its name what it does: task-3, or x-task-3-4 for two. Of a lane without that only its files are known, and only once
    it is reviewed or merged. What is not certain is not printed. ROOT is the folder of the lanes, CHANGED {lane: the files it changed}."""
    with open(path, encoding="utf-8") as f:
        _, items, needs, uses, said = load({"Task ": FENCE.sub("", f.read())})
    if not items:
        return
    waits, files, base = order(items, {n: needs[n] or set() for n in needs}), {t["name"]: t["files"] for t in items}, "refs/heads/" + branch
    mine = lambda plan: os.path.basename(plan) == os.path.basename(path)   # the same plan can be in another checkout
    inside = lambda commit, tip: true("merge-base", "--is-ancestor", commit, tip)

    def told(lane):
        m = re.search(r"(?:^|-)task-(\d+(?:-\d+)*)$", lane)
        names = {"Task %d" % int(n) for n in m[1].split("-")} if m else set()
        return names if names <= set(files) else set()

    def read(name, none):
        if not os.path.exists(os.path.join(root, name)):
            return none
        with open(os.path.join(root, name), encoding="utf-8") as f:
            return f.read().rstrip("\n")

    log = [line.split(" ", 5) for line in read("merges.log", "").splitlines()]   # the sixth, the plan, since 1.28.0
    made = {m[1] for m in log}
    collects = lambda own: bool(own) and made.issuperset(own)   # a lane of lanes: each of them is in the log
    taken, away, ended, unclear, starts = set(), set(), [], [], [base]   # away: files of work that is under way, or perhaps a task
    for _, commit, lane, _, _, plan in (m for m in log if len(m) == 6 and mine(m[5])):
        starts += [commit + "^1", commit + "^2"]
        touched = git("diff", "--name-only", "--no-renames", commit + "^1", commit)
        taken |= told(lane)
        ended += [(commit, n) for n in told(lane) if plan == path and near(files[n], touched)]
        if not told(lane) and not collects(git("rev-list", "--first-parent", commit + "^1.." + commit + "^2")):
            away.update(touched)
    for folder in map(os.path.dirname, glob.glob(glob.escape(root) + "/*/base")):
        lane = os.path.basename(folder)
        head, start, plan = "refs/heads/lane-" + lane, read(lane + "/base", ""), read(lane + "/plan", "-")
        own = git("rev-list", "--first-parent", start + ".." + head) if true("rev-parse", "-q", "--verify", head) else None
        if own is None or head == base or collects(own):
            continue
        does, now = told(lane) if mine(plan) else set(), changed.get(lane, [])
        merged = own and inside(head, base) and not git("-C", folder + "/tree", "status", "--porcelain")
        taken |= does
        starts += [start] * mine(plan)
        if not does and not merged and (not now or mine(plan) and lane not in waiting and not glob.glob(glob.escape(folder) + "/review-*.md")):
            unclear.append(lane)
        if not merged or mine(plan) and not does:
            away.update(now, *(files[n] for n in does))
    since = git("merge-base", "--octopus", *starts)[0] + ".." + base
    here = set(git("rev-list", since))
    byhand = set(git("rev-list", "--no-merges", since)).difference(*(git("rev-list", m[1] + "^1.." + m[1]) for m in log if len(m) == 6 and m[1] in here))
    away.update(git("diff-tree", "--stdin", "--no-commit-id", "--name-only", "--no-renames", "-r", input="".join(c + "\n" for c in byhand)))

    bases = [(branch, base, set())]
    for lane in (w for w in waiting if read(w + "/plan", "") == path):
        head = git("rev-parse", "--short=12", "refs/heads/lane-" + lane)[0]
        bases.append((head, head, {n for n in told(lane) if near(files[n], changed.get(lane, []))}))
    found = []
    for t in items if not unclear else []:
        n, body = t["name"], t["body"]
        if n in taken or needs[n] is None or any(not way(waits, n, u) for u in uses[n] - said[n]) or not certain(body, t["files"]) or near(t["files"], away):
            continue
        new = [p for p, kind in files_of(re.sub(r"(?m)^(\s*[-*]\s*)Test(\s*:)", r"\1Modify\2", body)).items() if kind == "create"]   # a test may be there already
        old = [p for p, kind in t["files"].items() if kind == "modify"]
        for word, tip, does in bases:
            there = lambda p: true("cat-file", "-e", "%s:%s" % (tip, p.rstrip("/")))
            if waits[n] <= does | {e for commit, e in ended if inside(commit, tip)} and all(map(there, old)) and not any(map(there, new)):
                name = "task-" + n.split()[1]
                while os.path.exists(os.path.join(root, name)) or true("rev-parse", "-q", "--verify", "refs/heads/lane-" + name):
                    name = "again-" + name   # a lane of another plan has it
                command = [os.path.join(os.path.dirname(os.path.abspath(__file__)), "lane.sh"), "new", "--plan", path, word, name]
                found.append("  %s\n    %s" % (body.splitlines()[0].lstrip("# "), " ".join(map(shlex.quote, command))))
                break
    print("\n".join(["計畫裡現在可以同時做的，各開一條 lane："] + found) if found else "計畫裡沒有可以同時做的" + (
        "（看不出這些 lane 在做什麼：%s。名稱寫成 task-3 或 task-3-4 就看得出來）" % "、".join(sorted(unclear)) if unclear else ""))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("plans", nargs="+", metavar="PLAN")
    ap.add_argument("--max", type=int, default=3, choices=range(1, 100), metavar="N")
    ap.add_argument("--out")
    ap.add_argument("--next", nargs="+", help=argparse.SUPPRESS)
    a = ap.parse_args()
    if a.next:
        changed = {}
        for line in sys.stdin:
            p, _, lane = line.rstrip("\n").rpartition("\t")
            changed.setdefault(lane, []).append(p)
        return beside(a.plans[0], a.next[0], a.next[1], a.next[2:], changed)
    stems = [os.path.splitext(os.path.basename(p))[0] for p in a.plans]
    same = next((i for i, c in enumerate(zip(*stems)) if len(set(c)) > 1), 0)   # 2026-01-01-app-06-api, ...-07-web: 06-api, 07-web
    cut = len(re.sub(r"[^-_.]*$", "", stems[0][:same]))
    labels = ["Task "] if len(stems) == 1 else [s[cut:] + "#" for s in stems]
    if len(set(labels)) < len(labels):
        ap.error("two plans with the same file name")
    texts = {}
    for path, label in zip(a.plans, labels):
        with open(path, encoding="utf-8") as f:
            texts[label] = f.read()
        if not TASK.search(texts[label]):
            print("%s: no \"### Task N\" sections" % path)
            return 1
    heads, items, needs, uses, said = load(texts)

    users = {}
    for t in items:
        for p, kind in t["files"].items():
            users.setdefault(p, []).append((t["name"], kind))
    shared = {p: u for p, u in users.items() if len(u) > 1}
    print("files changed by two or more tasks:" + ("" if shared else " none"))
    for p in sorted(shared):
        print("  %s: %s" % (p, ", ".join("%s (%s)" % u for u in shared[p])))
        late = [n for n, k in shared[p][1:] if k == "create"]
        if late:
            print("    created again by %s, after an earlier task changes it: check the plan" % ", ".join(late))
    for line, names, why in (("Files", [t["name"] for t in items if not t["files"]], "they could change anything: each gets a wave of its own in its plan, not against the other plans: give it Files first"),
                             ("Needs", [n for n in needs if needs[n] is None], "they wait for the tasks their Consumes line names and for shared files: any other result they use is not seen")):
        print("tasks without %s: %s" % (line, ", ".join(names) + "\n  " + why if names else "none"))

    waits, wave, last = order(items, {n: uses[n] if needs[n] is None else needs[n] for n in needs}), {}, {}
    missing = ["%s uses %s" % (n, u) for n in needs for u in sorted(uses[n] - said[n]) if not way(waits, n, u)]
    if missing:
        print("used (Consumes) but not waited for: %s\n  two agents would do them at the same time. Add it to Needs, or name it in a note on the Needs line when a\n"
              "  stand-in will do: - Needs: Task 1 (Task 6: stand-in). Nothing is cut until then." % "; ".join(missing))
        return 1
    while len(wave) < len(items):
        for t in waits:
            if t not in wave and all(n in wave for n in waits[t]):
                last[t] = max(sorted(waits[t]), key=wave.get, default=None)
                wave[t] = 1 + wave.get(last[t], 0)
    chain = [max(wave, key=wave.get)]
    while last[chain[0]]:
        chain.insert(0, last[chain[0]])
    print("longest chain: %d of %d tasks: %s" % (len(chain), len(items), " > ".join(chain)))
    print("  however many agents, it takes the time of these one after another: ask of each > whether it is real")
    dry = [w for w in range(1, max(wave.values()) + 1) if not any(t["run"] for t in items if wave[t["name"]] == w)]
    if 1 in dry:
        sys.exit("no real run in the first wave (%s): nothing is cut. Cut the plan along one path that runs, however thin, not by part, and end\n  a task of the first wave with: - 實跑：`command` → what it prints (the real program, not a test).\n  Nothing to run at all (documents only): do not cut it, lane.sh new --no-plan WHY" % ", ".join(t["name"] for t in items if wave[t["name"]] == 1))
    print("start the group with the real run (%s) with the first" % ", ".join(t["name"] for t in items if t["run"] and wave[t["name"]] == 1))
    print("waves without a real run (what they add is not proven until a later one): " + (", ".join(map(str, dry)) or "none"))
    if not all(re.search(r"(?m)^\s*(?:[-*]\s*)?\**額度到上限\**[ \t]*[:：]\**[ \t]*(繼續|關鍵路徑|等重置)[ \t]*(?:[（(。].*)?$", FENCE.sub("", h)) for h in heads.values()):   # hooks/dispatch_guard.py reads it
        print("no line 額度到上限：繼續, 關鍵路徑 or 等重置 before the first task: ask with the design, or a full quota stops the work to ask")
    out = []
    for w in range(1, max(wave.values()) + 1):
        print("wave %d: %s" % (w, ", ".join(t["name"] for t in items if wave[t["name"]] == w)))
        g = 0
        for label in labels:
            part = [t for t in items if wave[t["name"]] == w and t["plan"] == label]
            for k in range(0, len(part), a.max):
                g, group = g + 1, part[k:k + a.max]
                out.append((w, g, label, group))
                print("  group %d: %s" % (g, ", ".join(t["name"] for t in group)))
                after = set().union(*(waits[t["name"]] for t in group))
                if after:
                    print("    after: " + ", ".join(t["name"] for t in items if t["name"] in after))

    if a.out:
        os.makedirs(a.out, exist_ok=True)
        for w, g, label, group in out:
            with open(os.path.join(a.out, "wave-%d-group-%d.md" % (w, g)), "w", encoding="utf-8") as f:
                f.write(heads[label].rstrip() + "\n\n" + "\n".join(t["body"] for t in group))
        print("written to %s: start a group as soon as the tasks after its \"after:\" are merged, not when the whole wave is" % a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
