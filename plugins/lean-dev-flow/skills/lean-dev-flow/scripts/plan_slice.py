#!/usr/bin/env python3
"""Cuts a plan into waves of tasks for agents by the files its tasks change, not by feel.

    plan_slice.py PLAN.md [--max 3] [--out DIR]

Reads every "### Task N" section and the backticked paths on its Create:, Modify: and Test: lines (under **Files:**).
Notes in brackets are dropped first; only what looks like a path counts (a / or an extension, no space, no =).
A short path after a full one on the same task (`src/x.ts` after `packages/a/package.json`) is taken as inside the
same package; `{a,b}` is expanded.
Prints the files that two or more tasks change (create or modify), the tasks with no Files lines, then waves: a task
goes in a later wave than every earlier task it shares a file with (so a change waits for the task that creates the
file; a folder counts as every file in it), and a task with no Files waits for all before it and holds up all after it. Only the tasks of one wave can be
done at the same time. Each wave is cut into groups of at most --max tasks, one per agent.
--out DIR writes one file per group (wave-1-group-1.md, ...): the plan up to its first task, then the group's tasks.
Exit code 1 when the plan has no tasks.
"""
import argparse, os, re, sys

TASK = re.compile(r"(?m)^###\s+Task\s+(\d+)\b.*$")
FILES = re.compile(r"(?m)^\s*[-*]\s*(Create|Modify|Test)\s*:(.*)$")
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


def files_of(body):
    """{path: "create" or "modify"}; a file both created and changed in one task counts as created."""
    found, full = {}, None
    for kind, line in FILES.findall(body):
        while NOTE.search(line):
            line = NOTE.sub("", line)
        for raw in re.findall(r"`([^`]+)`", line):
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


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("plan")
    ap.add_argument("--max", type=int, default=3)
    ap.add_argument("--out")
    a = ap.parse_args()
    if a.max < 1:
        ap.error("--max must be 1 or more")
    with open(a.plan, encoding="utf-8") as f:
        head, items = tasks(f.read())
    if not items:
        print("%s: no \"### Task N\" sections" % a.plan)
        return 1

    users = {}
    for name, _, files, _ in items:
        for p, kind in files.items():
            users.setdefault(p, []).append((name, kind))
    shared = {p: u for p, u in users.items() if len(u) > 1}
    print("files changed by two or more tasks:" + ("" if shared else " none"))
    for p in sorted(shared):
        print("  %s: %s" % (p, ", ".join("%s (%s)" % u for u in shared[p])))
        late = [n for n, k in shared[p][1:] if k == "create"]
        if late:
            print("    created again by %s, after an earlier task changes it: check the plan" % ", ".join(late))
    blind = [name for name, _, files, has in items if not has or not files]
    print("tasks without Files: " + (", ".join(blind) if blind else "none"))
    if blind:
        print("  they could change anything: each gets a wave of its own")

    wave = {}
    for i, (name, _, files, _) in enumerate(items):
        before = items[:i]
        waits = [n for n, _, fs, _ in before if name in blind or n in blind or overlap(fs, files)]
        wave[name] = 1 + max((wave[n] for n in waits), default=0)
    waves = [[name for name, _, _, _ in items if wave[name] == w] for w in range(1, max(wave.values()) + 1)]
    out = []
    for w, names in enumerate(waves, 1):
        print("wave %d: %s" % (w, ", ".join(names)))
        for g in range(0, len(names), a.max):
            out.append((w, g // a.max + 1, names[g:g + a.max]))
            print("  group %d: %s" % (g // a.max + 1, ", ".join(names[g:g + a.max])))

    if a.out:
        os.makedirs(a.out, exist_ok=True)
        text = {name: body for name, body, _, _ in items}
        for w, g, names in out:
            with open(os.path.join(a.out, "wave-%d-group-%d.md" % (w, g)), "w", encoding="utf-8") as f:
                f.write(head.rstrip() + "\n\n" + "\n".join(text[t] for t in names))
        print("written to %s: start a wave only when the one before it is merged" % a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
