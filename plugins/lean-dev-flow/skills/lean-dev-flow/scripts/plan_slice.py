#!/usr/bin/env python3
"""Cuts plans into waves of tasks for agents by what each task needs and the files it changes, not by feel.

    plan_slice.py PLAN.md... [--max 3] [--out DIR]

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
import argparse, glob, os, re, shlex, sys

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


def files_of(body):
    """{path: "create" or "modify"}; a file both created and changed in one task counts as created."""
    found, full = {}, None
    for kind, line in FILES.findall(body):
        for raw in re.findall(r"`([^`]+)`", bare(line)):
            raw = re.sub(r":[\d,-]+$", "", raw.strip())
            raw = raw[2:] if raw.startswith("./") else raw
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


def beside(path, root, branch, waiting, touched):
    """For lane.sh: a hint which tasks of plan PATH can start now, beside the lanes WAITING (NAME=COMMIT) for BRANCH. ROOT is the folder of the
    lanes, TOUCHED the files they changed. The name of a lane says which tasks it does: task-3, or x-task-3-4 for two."""
    numbers = lambda lane: set(re.findall(r"\d+", (re.search(r"(?:^|-)task-\d+(-\d+)*$", lane) or [""])[0]))
    found = tasks(open(path, encoding="utf-8").read())[1]
    lanes = [p.split("/")[-2] for p in glob.glob(glob.escape(root) + "/*/base")]
    ours = sorted(p.split("/")[-2] for p in glob.glob(glob.escape(root) + "/*/plan") if open(p, encoding="utf-8").read().strip() == path)
    log = open(root + "/merges.log", encoding="utf-8") if os.path.exists(root + "/merges.log") else []
    merged = set().union(*(numbers(line.split()[2]) for line in log if line.rstrip("\n").split(" ", 5)[5:] == [path]))
    bases = [(branch, merged)] + [(w.split("=")[1][:12], merged | numbers(w.split("=")[0])) for w in waiting if w.split("=")[0] in ours]
    taken, can = merged.union(*map(numbers, lanes)), []
    for name, body, files, _ in found:
        try:
            n, needs = name.split()[1], needs_of(body, "Task ", ["Task "])
        except SystemExit:   # a line it cannot read, or a task of another plan: only this task is left out
            continue
        if needs is None:
            needs = named(" ".join(l for _, k, l in LINE.findall(body) if k == "Consumes"), "Task ", ["Task "]) - {name}
        base = next((b for b, done in bases if {x.split()[1] for x in needs} <= done), None)
        if base and files and n not in taken and not overlap(files, touched):
            command = [os.path.join(os.path.dirname(os.path.abspath(__file__)), "lane.sh"), "new", "--plan", path, base, "task-" + n]
            can.append("  %s\n    %s" % (body.splitlines()[0].lstrip("# "), " ".join(map(shlex.quote, command))))
    if found:
        print("\n".join(["計畫裡可能現在就能同時做的（看編號、Needs 和檔案；派出前確認：還沒做過、沒有人在做、彼此不改同一個檔）："] + can if can else ["計畫裡沒有可以同時做的"]))
        if not all(map(numbers, ours)):
            print("  看不出在做哪個 task 的 lane：%s（名稱寫成 task-3 就看得出來）" % "、".join(l for l in ours if not numbers(l)))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("plans", nargs="+", metavar="PLAN")
    ap.add_argument("--max", type=int, default=3, choices=range(1, 100), metavar="N")
    ap.add_argument("--out")
    ap.add_argument("--next", nargs="+", help=argparse.SUPPRESS)   # lane.sh: ROOT BRANCH NAME=COMMIT..., the touched files on stdin
    a = ap.parse_args()
    if a.next:
        return beside(a.plans[0], *a.next[:2], a.next[2:], [line.split("\t")[0] for line in sys.stdin])
    stems = [os.path.splitext(os.path.basename(p))[0] for p in a.plans]
    same = next((i for i, c in enumerate(zip(*stems)) if len(set(c)) > 1), 0)   # 2026-01-01-app-06-api, ...-07-web: 06-api, 07-web
    cut = len(re.sub(r"[^-_.]*$", "", stems[0][:same]))
    labels = ["Task "] if len(stems) == 1 else [s[cut:] + "#" for s in stems]
    if len(set(labels)) < len(labels):
        ap.error("two plans with the same file name")
    heads, items, needs, uses, said = {}, [], {}, {}, {}
    for path, label in zip(a.plans, labels):
        with open(path, encoding="utf-8") as f:
            heads[label], found = tasks(f.read())
        if not found:
            print("%s: no \"### Task N\" sections" % path)
            return 1
        for name, body, files, has in found:
            name = label + name.split()[1]
            items.append({"name": name, "plan": label, "body": body, "files": files if has else {}})
            needs[name] = needs_of(body, label, labels)
            lines = LINE.findall(body)
            uses[name] = named(" ".join(l for _, k, l in lines if k == "Consumes"), label, labels) - {name}
            said[name] = named(" ".join(l for _, k, l in lines if k != "Consumes"), label, labels)
            items[-1].update(run=bool(RUN.search(FENCE.sub("", body))))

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
