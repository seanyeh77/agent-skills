#!/usr/bin/env python3
"""SessionStart hook: one line when this process has loaded an older copy of a skill than there is. Reads local files only.

What it knows: Claude Code leaves a mark (.in_use/<pid>) in every plugin copy that a running process has loaded, and
this plugin's own copy is CLAUDE_PLUGIN_ROOT. A copy is old when the same plugin has a newer one next to it (synced from
claude.ai: NAME~g2, ~g3; from a marketplace: .orphaned_at). It does not look for versions that are not installed here yet:
the plugin `all` does. Right after a start the marks may be missing; then it takes the newest copy as the loaded one, so a
copy that arrived too late for this start shows at the next /clear.

LEAN_DEV_FLOW_SOURCE=off turns it off. The marks and folders are internal formats: anything unexpected means silence."""
import contextlib, glob, json, os, re


def read(path):
    with contextlib.suppress(OSError, ValueError), open(path, encoding="utf-8") as f:
        return json.load(f)


class Copy:
    def __init__(self, info, path, group, gen):
        info = info if isinstance(info, dict) else {}
        self.name, self.version, self.path, self.group, self.gen, self.mark = info.get("name"), info.get("version"), path, group, gen, 0
        self.number = tuple(map(int, re.findall(r"\d+", str(self.version))))


def born(pid):
    """Start time of a process as the marks have it; None where there is no /proc."""
    with contextlib.suppress(OSError), open("/proc/%s/stat" % pid) as f:
        return f.read().rsplit(")", 1)[1].split()[19]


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


def turned_off(top):
    """NAME@SOURCE of the plugins that the settings turn off; the later file wins. Such a copy can have a mark all the same."""
    project, on = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd(), {}
    for path in (os.path.dirname(top) + "/settings.json", project + "/.claude/settings.json", project + "/.claude/settings.local.json"):
        d = read(path)
        d = d.get("enabledPlugins") if isinstance(d, dict) else None
        on.update(d if isinstance(d, dict) else {})
    return {k for k, v in on.items() if v is False}


def main():
    if os.environ.get("LEAN_DEV_FLOW_SOURCE", "").lower() == "off":
        return
    top = os.path.join(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude"), "plugins")
    own = os.path.realpath(os.environ["CLAUDE_PLUGIN_ROOT"])
    me = read(own + "/.claude-plugin/plugin.json")["name"]
    copies = [c for c in installed(top, os.environ.get("CLAUDE_PID", "")) if isinstance(c.name, str)]
    marked, off = any(c.mark for c in copies), turned_off(top)
    copies = [c for c in copies if "%s@%s" % (c.name, "synced" if c.path.startswith(top + "/synced/") else c.path.split("/")[-3]) not in off]
    loaded = {}
    for c in sorted(copies, key=lambda c: (c.mark, c.gen > 0, c.number, c.gen)):
        if c.name != me and (c.mark or not marked and c.gen) or os.path.realpath(c.path) == own:
            loaded[c.name] = c

    old, synced = [], False
    for name, c in sorted(loaded.items()):
        best = max((x for x in copies if x.group == c.group), key=lambda x: (x.gen, x.number))
        if best.gen > c.gen:
            old.append("%s %s（已有 %s）" % (name, c.version or "舊版", best.version or "較新的副本"))
            synced |= c.path.startswith(top + "/synced/")     # a synced copy is refreshed only by a restart
    if old:   # cck (README.md) restarts the sessions that run an old copy once they are idle; Remote Control refuses /reload-plugins
        cck = any("cck trigger" in open(p, errors="replace").read() for p in glob.glob((os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")) + "/systemd/user/*.path"))
        line = "載入的 skill 是舊副本：%s%s。請%s（/clear 不會重新載入外掛）。" % (
            "、".join(old[:3]), " 等 %d 個" % len(old) if len(old) > 3 else "",
            "重開 Claude Code" if synced else "等 cck 在這段對話閒置 10 分鐘後自動重開，不必打 /reload-plugins" if cck else
            "重開 Claude Code（在本機終端機裡也可以打 /reload-plugins，遠端連線不能用）")
        print(json.dumps({"systemMessage": line, "hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": line}}))


if __name__ == "__main__":
    import hook_log   # next to this file: runs main, counts what the hook did, exits 0
    hook_log.run("stale_skill", main)
