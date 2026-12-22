#!/usr/bin/env python3
"""SessionStart hook: one line when this process has loaded an older copy of a skill than there is. Reads local files only.

What it knows: Claude Code leaves a mark (.in_use/<pid>) in every plugin copy that a running process has loaded, and
this plugin's own copy is CLAUDE_PLUGIN_ROOT. A copy is old when
  - the same plugin has a newer copy next to it (synced from claude.ai: NAME~g2, ~g3; from a marketplace: .orphaned_at)
  - or, for plugins of this plugin's author, a higher version is in another copy, in a marketplace clone, or in
    origin/main of the repository that LEAN_DEV_FLOW_SOURCE names (as of its last fetch or push).
What it cannot know: a version that nothing on this machine has seen yet. Right after a start the marks may be missing;
then it takes the newest copy as the loaded one, so a copy that arrived too late for this start shows at the next /clear.
So it also says, once per machine, that auto-update was never turned on for the marketplace this plugin came from (a third
party's starts off): without it no new version arrives here. Turned off by hand counts as an answer.

LEAN_DEV_FLOW_SOURCE=off turns it off. The marks and folders are internal formats: anything unexpected means silence."""
import glob, json, os, re, subprocess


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


def turned_off(top):
    """NAME@SOURCE of the plugins that the settings turn off; the later file wins. Such a copy can have a mark all the same."""
    project, on = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd(), {}
    for path in (os.path.dirname(top) + "/settings.json", project + "/.claude/settings.json", project + "/.claude/settings.local.json"):
        d = read(path)
        d = d.get("enabledPlugins") if isinstance(d, dict) else None
        on.update(d if isinstance(d, dict) else {})
    return {k for k, v in on.items() if v is False}


def no_auto_update(top, own):
    """The name of the marketplace this copy came from when its auto-update was never set, the first time; else None."""
    conf, shop = os.path.dirname(top), own.split(os.sep)[-3]
    known = (read(top + "/known_marketplaces.json") or {}).get(shop)
    if not known or not own.startswith(os.path.realpath(top) + "/cache/") or os.environ.get("DISABLE_AUTOUPDATER"):
        return None
    wanted = ((read(conf + "/settings.json") or {}).get("extraKnownMarketplaces") or {}).get(shop) or {}
    if known["source"]["source"] in ("directory", "file") or "autoUpdate" in known or "autoUpdate" in wanted:
        return None
    os.close(os.open(conf + "/lean-dev-flow-auto-update-said", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
    return shop


def main():
    if os.environ.get("LEAN_DEV_FLOW_SOURCE", "").lower() == "off":
        return
    top = os.path.join(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude"), "plugins")
    own = os.path.realpath(os.environ["CLAUDE_PLUGIN_ROOT"])
    me = Copy(read(own + "/.claude-plugin/plugin.json"))
    copies = [c for c in installed(top, os.environ.get("CLAUDE_PID", "")) if isinstance(c.name, str)]
    marked, off = any(c.mark for c in copies), turned_off(top)
    copies = [c for c in copies if "%s@%s" % (c.name, "synced" if c.path.startswith(top + "/synced/") else c.path.split("/")[-3]) not in off]
    loaded = {}
    for c in sorted(copies, key=lambda c: (c.mark, c.gen > 0, c.number, c.gen)):
        if c.name != me.name and (c.mark or not marked and c.gen) or os.path.realpath(c.path) == own:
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
    lines = []
    if old:   # cck (README.md) restarts the sessions that run an old copy once they are idle; Remote Control refuses /reload-plugins
        cck = any("cck trigger" in open(p, errors="replace").read() for p in glob.glob((os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")) + "/systemd/user/*.path"))
        lines.append("載入的 skill 是舊副本：%s%s。請%s%s（/clear 不會重新載入外掛）。" % (
            "、".join(old[:3]), " 等 %d 個" % len(old) if len(old) > 3 else "",
            "".join(s + "，" for s in dict.fromkeys(steps)) + ("再" if steps else ""),
            "重開 Claude Code" if synced else "等 cck 在這段對話閒置 10 分鐘後自動重開，不必打 /reload-plugins" if cck else
            "重開 Claude Code（在本機終端機裡也可以打 /reload-plugins，遠端連線不能用）"))
    try:
        shop = no_auto_update(top, own)
    except Exception:   # said before, or a file that looks different
        shop = None
    if shop:
        lines.append("%s 沒有打開自動更新，出了新版這台機器不會知道。要打開：在 /plugin 的 Marketplaces 分頁選它，打開自動更新；或請 Claude 在使用者的 settings.json 的 "
                     "extraKnownMarketplaces.%s 加上 \"autoUpdate\": true。（只提醒這一次）" % (shop, shop))
    if lines:
        print(json.dumps({"systemMessage": "".join(lines), "hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": "".join(lines)}}))


if __name__ == "__main__":
    import hook_log   # next to this file: runs main, counts what the hook did, exits 0
    hook_log.run("stale_skill", main)
