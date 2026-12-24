#!/usr/bin/env python3
"""Keeps the plugins of this marketplace up to date in sessions that stay open for days.

Claude Code looks for new versions only a while after a session starts. So at each message of the user (UserPromptSubmit):
  - in the background, at most once a minute on this machine: asks the marketplace's repository for its newest commit (git
    ls-remote). If that one was not handled yet: claude plugin marketplace update, then claude plugin update for every
    plugin installed from it. After a failure it waits ten minutes;
  - a plugin whose installed version changed since this session last heard of it is named once, with the files of its skills:
    the open session keeps the old text until it is restarted (cck, README.md).
At SessionStart it only notes the installed versions. Only where the user turned auto-update on for this marketplace, as
Claude Code decides it. Off: AGENT_SKILLS_UPDATE=off. Sends nothing but that request. Anything unexpected means silence.

    update.py          < the call as Claude Code sends it
    update.py --check  the background part"""
import contextlib, glob, json, os, re, shutil, subprocess, sys, time

EVERY_S, AFTER_FAILURE_S, KEEP_S = 60, 600, 30 * 86400
CONF = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
STATE = CONF + "/agent-skills-update"   # next: not before this time; done: the commit handled last; SESSION.json: versions it heard of


def read(path):
    with contextlib.suppress(OSError, ValueError), open(path, encoding="utf-8") as f:
        d = json.load(f)
        return d if isinstance(d, dict) else {}
    return {}


def text(name):
    with contextlib.suppress(OSError), open(STATE + "/" + name, encoding="utf-8") as f:
        return f.read().strip()
    return ""


def write(name, what):
    tmp = "%s/%s.%d.tmp" % (STATE, name, os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(what)
    os.replace(tmp, STATE + "/" + name)


def shop():
    """The marketplace this copy was installed from; None for a copy that was not (--plugin-dir, synced)."""
    root = os.path.realpath(os.environ.get("CLAUDE_PLUGIN_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    parts = os.path.relpath(root, os.path.realpath(CONF + "/plugins/cache")).split(os.sep)
    return parts[0] if len(parts) == 3 and parts[0] != ".." else None


def wanted(name):
    """The marketplace's source when auto-update is on for it, else None."""
    off = any(os.environ.get(k) for k in ("DISABLE_UPDATES", "DISABLE_AUTOUPDATER", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"))
    known = read(CONF + "/plugins/known_marketplaces.json").get(name) or {}
    mine = (read(CONF + "/settings.json").get("extraKnownMarketplaces") or {}).get(name) or {}
    on = mine.get("autoUpdate", known.get("autoUpdate"))
    return known.get("source") if on is True and (not off or os.environ.get("FORCE_AUTOUPDATE_PLUGINS")) else None


def installed(name):
    """(plugin, entry) of every install from this marketplace."""
    for key, entries in (read(CONF + "/plugins/installed_plugins.json").get("plugins") or {}).items():
        if key.endswith("@" + name):
            for e in entries:
                yield key[:-len(name) - 1], e


def due():
    return time.time() >= float(text("next") or 0)


def check(name, source):
    import fcntl
    with open(STATE + "/lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)   # another session is at it: BlockingIOError, the end
        if not due():
            return
        write("next", str(time.time() + AFTER_FAILURE_S))   # stands when anything below fails or is killed
        url = "https://github.com/%s" % source["repo"] if source["source"] == "github" else source["url"]
        run = lambda *a, t=120, **k: subprocess.run(a, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=t, check=True, **k).stdout
        newest = run("git", "ls-remote", "--exit-code", "--", url, source.get("ref") or "HEAD", t=20, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"}).split()[0]
        if newest != text("done"):
            claude = shutil.which("claude") or os.environ["CLAUDE_CODE_EXECPATH"]
            run(claude, "plugin", "marketplace", "update", name)
            for plugin, e in list(installed(name)):
                if not e.get("projectPath") or os.path.isdir(e["projectPath"]):
                    run(claude, "plugin", "update", "%s@%s" % (plugin, name), "--scope", e["scope"], cwd=e.get("projectPath") or CONF)
            write("done", newest)
        write("next", str(time.time() + EVERY_S))
        for old in glob.glob(STATE + "/*.json"):
            if time.time() - os.path.getmtime(old) > KEEP_S:
                os.unlink(old)


def news(name, call):
    """What to tell this session, once for each new version."""
    file = re.sub(r"[^\w-]", "", str(call.get("session_id") or "")) + ".json"
    cwd = str(call.get("cwd") or "")
    now, where = {}, {}
    for plugin, e in installed(name):
        project = (e.get("projectPath") or "").rstrip("/")
        if not project or (cwd + "/").startswith(project + "/"):
            now[plugin], where[plugin] = e.get("version"), e.get("installPath") or ""
    heard, asked = read(STATE + "/" + file), call.get("hook_event_name") == "UserPromptSubmit"
    if not heard or asked and heard != now:   # a restart (SessionStart of the same session) leaves the news for the next message
        write(file, json.dumps(now))
    new = [(p, heard[p], v) for p, v in sorted(now.items()) if asked and p in heard and heard[p] != v]
    files = [f for p, _, _ in new for f in sorted(glob.glob(glob.escape(where[p]) + "/skills/*/SKILL.md"))]
    if not files:
        return None
    short = "外掛已更新：" + "、".join("%s %s → %s" % n for n in new)
    return {"systemMessage": short, "hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext":
            short + "。這個 session 重開前，Skill 工具給的可能還是舊版。這段對話用過、之後還會用到的 skill，開始下一件工作前改讀新的那份；"
            "做到一半的工作照原來的版本做完；沒用過的不用讀：\n" + "\n".join(files)}}


def main():
    name = shop() if os.environ.get("AGENT_SKILLS_UPDATE", "").lower() != "off" else None
    source = wanted(name) if name else None
    if not source:
        return
    os.makedirs(STATE, mode=0o700, exist_ok=True)
    if sys.argv[1:] == ["--check"]:
        return check(name, source)
    call = json.load(sys.stdin)
    if call.get("hook_event_name") == "UserPromptSubmit" and due():
        subprocess.Popen([sys.executable, "-I", os.path.abspath(__file__), "--check"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True, cwd=CONF)
    said = news(name, call)
    if said:
        print(json.dumps(said, ensure_ascii=False))


if __name__ == "__main__":
    with contextlib.suppress(Exception):
        main()
