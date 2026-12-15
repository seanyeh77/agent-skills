#!/usr/bin/env python3
"""Cuts a plan into pieces for agents by the files its tasks change, not by feel.

    plan_slice.py PLAN.md [--max 3] [--out DIR]

Reads every "### Task N" section and the backticked paths on its Create:, Modify: and Test: lines (under **Files:**).
Prints the files that two or more tasks change, then groups of at most --max tasks that share no file, filled in the
order of the plan. Tasks that share files stay in one group; when they are more than --max, the files they share go to
step 0: one agent makes those changes first, alone, and the tasks are then grouped as if they did not share them.
--out DIR writes one file per group (group-1.md, ...): the plan up to its first task, then the text of the group's tasks;
and step-0.md with the shared files, when there are any. Exit code 1 when the plan has no tasks.
"""
import argparse, os, re, sys

TASK = re.compile(r"(?m)^###\s+Task\s+(\d+)\b.*$")
FILES = re.compile(r"(?m)^\s*[-*]\s*(?:Create|Modify|Test)\s*:(.*)$")


def tasks(text):
    """(text before the first task, [(name, text, {files})])."""
    found = list(TASK.finditer(text))
    if not found:
        return text, []
    out = []
    for i, m in enumerate(found):
        end = found[i + 1].start() if i + 1 < len(found) else len(text)
        after = re.compile(r"(?m)^#{1,3}\s").search(text, m.end(), end)   # a heading that is not part of the task
        body = text[m.start():after.start() if after else end]
        files = {re.sub(r":[\d,-]+$", "", p.strip()) for line in FILES.findall(body) for p in re.findall(r"`([^`]+)`", line)}
        out.append(("Task " + m[1], body.rstrip() + "\n", files))
    return text[:found[0].start()], out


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
    for name, _, files in items:
        for p in files:
            users.setdefault(p, []).append(name)
    shared = {p: names for p, names in users.items() if len(names) > 1}
    print("files changed by two or more tasks:" + ("" if shared else " none"))
    for p in sorted(shared):
        print("  %s: %s" % (p, ", ".join(shared[p])))

    # Tasks that share a file belong together: connected groups, in the order of their first task.
    order = [name for name, _, _ in items]
    files = {name: set(fs) for name, _, fs in items}

    def connected():
        parts = []
        for name in order:
            touching = [g for g in parts if any(files[name] & files[t] for t in g)]
            merged = [name] + [t for g in touching for t in g]
            parts = [g for g in parts if g not in touching] + [sorted(merged, key=order.index)]
        return sorted(parts, key=lambda g: order.index(g[0]))

    step0 = set()
    for part in connected():
        if len(part) > a.max:
            step0 |= {p for p in shared if any(p in files[t] for t in part)}
    for name in order:
        files[name] -= step0
    print("step 0: " + (", ".join(sorted(step0)) if step0 else "none"))

    groups = []
    for part in connected():          # first fit: the first group with room
        home = next((g for g in groups if len(g) + len(part) <= a.max), None)
        if home is None:
            groups.append(list(part))
        else:
            home += part
    for i, g in enumerate(groups, 1):
        g.sort(key=order.index)
        print("group %d: %s" % (i, ", ".join(g)))

    if a.out:
        os.makedirs(a.out, exist_ok=True)
        text = {name: body for name, body, _ in items}
        for i, g in enumerate(groups, 1):
            with open(os.path.join(a.out, "group-%d.md" % i), "w", encoding="utf-8") as f:
                f.write(head.rstrip() + "\n\n" + "\n".join(text[t] for t in g))
        if step0:
            with open(os.path.join(a.out, "step-0.md"), "w", encoding="utf-8") as f:
                f.write(head.rstrip() + "\n\n## Step 0\n\nThese files are changed by several tasks. Make the parts they share"
                        " first, alone, and commit, before the groups start.\n\n"
                        + "".join("- `%s`: %s\n" % (p, ", ".join(shared[p])) for p in sorted(step0)))
        print("written to %s" % a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
