#!/usr/bin/env python3
"""How the skills of this repository are used on this machine, for the review of a skill (see CLAUDE.md).

    scripts/skill_usage.py [--since 2026-01-31] [--also NAME ...] [--root ~/.claude/projects]

Read-only, prints only names, dates and counts, never what was said. One row per main session that loaded a skill:
  loaded       first load: by the model (Skill tool) or typed (/name)
  context      tokens already in the conversation at that moment
  first write  whether the load came before the first change to a file (temporary files and ~/.claude do not count;
               changes made by shell commands are recognised by SHELL_WRITE, so some are missed)
  refs         files in references/ that were opened (Read, cat, sed -n, head), out of those that exist; their names end the row
  check        times a check script of the skill was run
  replies      messages from the user after the load; many can mean corrections, read the session to know
Work done by subagents counts for refs and check. Chats on claude.ai and other machines are not in here.
Per skill it then lists its scripts (scripts/ and templates/scripts/) with the number of sessions that ran each, whether
or not they loaded the skill. Sessions started in this repository or in a scratch folder count neither there nor in the first line:
they are the skills' own development and tests.
Last, what the hooks of lean-dev-flow did, from the log they write on this machine (hooks/hook_log.py).
The transcript is an internal format that may change: check odd figures by hand.
"""
import argparse, collections, datetime as D, glob, json, os, re

HOOK_LOG = os.path.join(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude"), "lean-dev-flow-hooks.log")

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# How a skill's check is called when it is not a check* file in its own scripts/ folder.
CHECKS = {"ui-design-system": r"@seanyeh77/ui-cli\S* check\b"}
AUTO = re.compile(r"<task-notification>|\[SYSTEM NOTIFICATION|Another Claude session sent|<agent-message"
                  r"|<local-command|<command-name>|<system-reminder>|\[Request interrupted")
SHELL_WRITE = re.compile(r"\bsed -i|write_text\(|\bgit (commit|apply|cherry-pick)\b|\bcat >|\btee ")
SHELL_READ = re.compile(r"\b(cat|head|tail|less|sed -n)\b")
TYPED = re.compile(r"<command-name>/?([\w:-]+)</command-name>")


def lines(path):
    with open(path, errors="replace") as f:
        for line in f:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if isinstance(d, dict) and d.get("timestamp") and d.get("type") in ("user", "assistant"):
                yield d


def day(stamp):
    return D.datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone().strftime("%Y-%m-%d")


def blocks(d):
    c = (d.get("message") or {}).get("content")
    return [{"type": "text", "text": c}] if isinstance(c, str) else [b for b in c or [] if isinstance(b, dict)]


def known(also):
    skills = {}
    for s in sorted(glob.glob(REPO + "/plugins/*/skills/*/")):
        name = os.path.basename(s.rstrip("/"))
        checks = [re.escape(os.path.basename(p)) for p in glob.glob(s + "scripts/check*")]
        checks += [CHECKS[name]] if name in CHECKS else []
        scripts = {os.path.basename(p) for p in glob.glob(s + "scripts/*") + glob.glob(s + "templates/scripts/*")
                   if p.endswith((".py", ".sh")) and not os.path.basename(p).startswith(("test_", "_"))}
        skills[name] = ({os.path.basename(p) for p in glob.glob(s + "references/*.md")},
                        re.compile("|".join(checks)) if checks else None, scripts)
    for name in also:
        skills.setdefault(name, (set(), None, set()))
    return skills


def project_file(path):
    path = os.path.expanduser(path or "")
    return bool(path) and not path.startswith(("/tmp/", os.path.expanduser("~/.claude/")))


def session(path, skills, since):
    """{skill: row}, whether the session wrote a project file, the scripts it ran, whether it started in this repository."""
    rows, context, wrote, ran = {}, 0, False, set()
    names = set().union(*(v[2] for v in skills.values()))

    def load(name, when):
        name = name.split(":")[-1]
        if name in skills and name not in rows:
            rows[name] = {"when": when, "context": context, "late": wrote, "refs": set(), "check": 0, "replies": 0}

    def tool(b, main):
        nonlocal wrote
        i = b.get("input") or {}
        if main and b.get("name") == "Skill":
            load(str(i.get("skill") or ""), when)
        if b.get("name") in ("Edit", "Write", "NotebookEdit") and project_file(i.get("file_path") or i.get("notebook_path")):
            wrote = True
        command = i.get("command") or "" if b.get("name") == "Bash" else ""
        if SHELL_WRITE.search(command) and "/tmp/" not in command:
            wrote = True
        ran.update(n for n in names if re.search(r"(?<![\w.-])" + re.escape(n) + r"\b", command))
        opened = i.get("file_path") or "" if b.get("name") == "Read" else command if SHELL_READ.search(command) else ""
        for name, r in rows.items():
            refs, check, _ = skills[name]
            r["refs"] |= {x for x in refs if "%s/references/%s" % (name, x) in opened}
            if check and check.search(command):
                r["check"] += 1

    events = [(d["timestamp"], 0, d) for d in lines(path)]
    cwd = next((d.get("cwd") for _, _, d in events if d.get("cwd")), "") or ""
    here = cwd == REPO or cwd.startswith((REPO + os.sep, "/tmp/")) or "/scratchpad/" in cwd + "/"
    for p in glob.glob(path[:-len(".jsonl")] + "/subagents/**/*.jsonl", recursive=True):
        events += [(d["timestamp"], 1, d) for d in lines(p)]
    if not events or max(e[0] for e in events) < since:
        return None
    for when, side, d in sorted(events, key=lambda e: e[:2]):
        u = (d.get("message") or {}).get("usage") or {}
        main = not side and not d.get("isSidechain")
        if u and main:
            context = sum(u.get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
        bs = blocks(d)
        for b in bs:
            if b.get("type") == "tool_use":
                tool(b, main)
        if d["type"] == "user" and main and not d.get("isMeta") and not d.get("isCompactSummary") \
                and not any(b.get("type") == "tool_result" for b in bs):
            text = " ".join(b.get("text", "") for b in bs if b.get("type") == "text")
            for name in TYPED.findall(text):
                load(name, when)
            if text.strip() and not AUTO.search(text):
                for r in rows.values():
                    r["replies"] += 1
    return rows, wrote, ran, here


def hooks(since):
    """{(hook, kind): count} from the log the lean-dev-flow hooks write; None when there is no log."""
    found = None
    for path in (HOOK_LOG + ".old", HOOK_LOG):   # .old: the log before it was full
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                found = (found or []) + [l.split() for l in f]
        except OSError:
            pass
    if found is None:
        return None
    return collections.Counter((l[1], l[2]) for l in found if len(l) >= 3 and l[0][:10] >= since)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--since", default="", help="sessions with activity on or after this date (UTC)")
    ap.add_argument("--also", nargs="*", default=[], help="skills that are not in this repository")
    ap.add_argument("--root", default="~/.claude/projects")
    a = ap.parse_args()
    if a.since:
        D.date.fromisoformat(a.since)
    skills = known(a.also)
    found = [session(p, skills, a.since) for p in sorted(glob.glob(os.path.expanduser(a.root) + "/*/*.jsonl"))]
    found = [f for f in found if f]
    by, runs = collections.defaultdict(list), collections.Counter()
    for rows, _, ran, here in found:
        for name, r in rows.items():
            by[name].append(r)
        if not here:
            runs.update(ran)
    wrote = [rows for rows, w, _, here in found if w and not here]
    print("%d sessions; outside this repository %d wrote project files, %d of those loaded none of these skills"
          % (len(found), len(wrote), sum(not r for r in wrote)))
    for name in skills:
        rs, (refs, check, scripts) = sorted(by[name], key=lambda r: r["when"]), skills[name]
        print("\n%s: loaded in %d sessions" % (name, len(rs)) + (", %d before the first write" % sum(not r["late"] for r in rs) if rs else ""))
        for r in rs:
            print(("  %s  context %4dk  %-18s refs %s  check %s  replies %d" % (
                day(r["when"]), r["context"] // 1000, "after first write" if r["late"] else "before first write",
                "%d/%d" % (len(r["refs"]), len(refs)) if refs else "-", r["check"] if check else "-", r["replies"])
                   + ("  read " + ",".join(sorted(x[:-3] for x in r["refs"])) if r["refs"] else "")).rstrip())
        if scripts:
            print("  scripts, sessions outside this repository: " + ", ".join(
                "%s %d" % (s, runs[s]) for s in sorted(scripts, key=lambda s: (-runs[s], s))))
    counted = hooks(a.since)
    print("\nlean-dev-flow hooks: " + ("no log yet (%s)" % HOOK_LOG if counted is None else
          ", ".join("%s %s %d" % (h, k, n) for (h, k), n in sorted(counted.items())) or "nothing logged in this period"))


if __name__ == "__main__":
    main()
