#!/usr/bin/env python3
"""SessionStart hook: one line when this process has loaded an older copy of a skill than there is. Reads local files only.

What it knows: Claude Code leaves a mark (.in_use/<pid>) in every plugin copy that a running process has loaded, and
this plugin's own copy is CLAUDE_PLUGIN_ROOT. A copy is old when
  - the same plugin has a newer copy next to it (synced from claude.ai: NAME~g2, ~g3; from a marketplace: .orphaned_at)
  - or, for plugins of this plugin's author, a higher version is in another copy, in a marketplace clone, or in
    origin/main of the repository that LEAN_DEV_FLOW_SOURCE names (as of its last fetch or push).
What it cannot know: a version that nothing on this machine has seen yet. Right after a start the marks may be missing;
then it takes the newest copy as the loaded one, so a copy that arrived too late for this start shows at the next /clear.

LEAN_DEV_FLOW_SOURCE=off turns it off. The marks and folders are internal formats: anything unexpected means silence."""
import glob, json, os, re, subprocess, sys


def read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def number(v):
    return tuple(map(int, v.split("."))) if isinstance(v, str) and re.fullmatch(r"\d+(\.\d+)*", v) else ()


class Copy:
    def __init__(self, info, path="", group="", gen=0):
        info = info if isinstance(info, dict) else {}
        author = info.get("author")
        self.name, self.version = info.get("name"), info.get("version")
        self.author = author.get("name") if isinstance(author, dict) else None
        self.path, self.group, self.gen, self.number, self.mark = path, group, gen, number(self.version), 0


def born(pid):
    """Start time of a process as the marks have it; None where there is no /proc."""
    try:
        with open("/proc/%s/stat" % pid) as f:
            return f.read().rsplit(")", 1)[1].split()[19]
    except OSError:
        return None


def installed(top, pid):
    start = born(pid)
    for path in glob.glob(top + "/synced/*/*/") + glob.glob(top + "/cache/*/*/*/"):
        path = path.rstrip("/")
        if not os.path.isdir(path + "/skills"):
            continue
        synced = path.startswith(top + "/synced/")
        base, _, gen = path.partition("~g") if synced else (os.path.dirname(path), "", "")
        c = Copy(read(path + "/.claude-plugin/plugin.json"), path, base, int(gen) if gen.isdigit() else 1)
        if not synced:
            c.gen = 0 if os.path.exists(path + "/.orphaned_at") else 1
        mark = path + "/.in_use/%s" % pid
        m = read(mark)
        if isinstance(m, dict) and (start is None or str(m.get("procStart")) == start):
            c.mark = os.path.getmtime(mark)
        yield c


def published(top, names):
    for n in names:
        for p in glob.glob("%s/marketplaces/*/plugins/%s/.claude-plugin/plugin.json" % (top, glob.escape(n))):
            yield Copy(read(p))
    repo = os.environ.get("LEAN_DEV_FLOW_SOURCE")
    if not repo:
        return
    for n in names:
        r = subprocess.run(["git", "-C", os.path.expanduser(repo), "show", "origin/main:plugins/%s/.claude-plugin/plugin.json" % n],
                           capture_output=True, timeout=1)
        if r.returncode == 0:
            yield Copy(json.loads(r.stdout))


def main():
    if os.environ.get("LEAN_DEV_FLOW_SOURCE", "").lower() == "off":
        return
    top = os.path.join(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude"), "plugins")
    own = os.path.realpath(os.environ["CLAUDE_PLUGIN_ROOT"])
    me = Copy(read(own + "/.claude-plugin/plugin.json"))
    copies = [c for c in installed(top, os.environ.get("CLAUDE_PID", "")) if isinstance(c.name, str)]
    marked = any(c.mark for c in copies)
    loaded = {}
    for c in sorted(copies, key=lambda c: (c.mark, c.gen > 0, c.number, c.gen)):
        if c.name != me.name and (c.mark or not marked and c.gen):
            loaded[c.name] = c
        elif os.path.realpath(c.path) == own:
            loaded[c.name] = c
    mine = {n for n, c in loaded.items() if me.author in [x.author for x in copies if x.group == c.group]}
    others = [c for c in list(published(top, sorted(mine))) + copies if c.gen or not c.path]

    old, steps, synced = [], [], False
    for name, c in sorted(loaded.items()):
        near = max((x for x in copies if x.group == c.group), key=lambda x: (x.gen, x.number))
        near = near if near.gen > c.gen else c
        far = max((x for x in others if name in mine and x.name == name and x.author == me.author and x.number),
                  key=lambda x: x.number, default=near)
        fetch = bool(near.number) and far.number > near.number     # the newest one is not installed here yet
        best = far if fetch else near
        if best is c:
            continue
        old.append("%s %s（已有 %s）" % (name, c.version or "舊版", best.version or "較新的副本"))
        synced |= c.path.startswith(top + "/synced/")     # a synced copy is refreshed only by a restart
        if fetch:
            steps.append("在 claude.ai 按「Check for updates」" if c.path.startswith(top + "/synced/") else
                         "執行 claude plugin marketplace update 和 claude plugin update %s@%s" % (name, c.path.split("/")[-3]))
    if old:
        line = "載入的 skill 是舊副本：%s%s。請%s%s（/clear 不會重新載入外掛）。" % (
            "、".join(old[:3]), " 等 %d 個" % len(old) if len(old) > 3 else "",
            "".join(s + "，" for s in dict.fromkeys(steps)) + ("再" if steps else ""),
            "重開 Claude Code" if synced else "打 /reload-plugins，或重開 Claude Code")
        print(json.dumps({"systemMessage": line, "hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": line}}))


if __name__ == "__main__":
    try:
        import hook_log   # next to this file: counts what the hook did
    except Exception:
        hook_log = None
    if hook_log:
        hook_log.run("stale_skill", main)
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
