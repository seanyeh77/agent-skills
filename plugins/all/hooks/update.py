#!/usr/bin/env python3
"""Keeps the plugins of this marketplace up to date in sessions that stay open for days.

Claude Code looks for new versions only a while after a session starts. So at each message of the user (UserPromptSubmit):
  - in the background, at most once a minute on this machine: asks the marketplace's repository for its newest commit (git
    ls-remote). If that one was not handled yet: claude plugin marketplace update, then claude plugin update for every
    plugin installed from it that the marketplace still has. One that fails does not stop the others; after a failure all of
    it is tried again, ten minutes later (last-error says what it was);
  - a plugin whose installed version changed since this session last heard of it is named once, with the files of its skills:
    what the conversation has read of a skill stays as it was.
At SessionStart it only notes the installed versions. Only where the user turned auto-update on for this marketplace, as
Claude Code decides it. Off: AGENT_SKILLS_UPDATE=off. Sends nothing but that request. Anything unexpected means silence.
Linux and macOS (fcntl).

    update.py          < the call as Claude Code sends it
    update.py --check  the background part"""
import contextlib, fcntl, glob, json, os, re, shutil, subprocess, sys, time

EVERY_S, AFTER_FAILURE_S, KEEP_S = 60, 600, 30 * 86400
CONF = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
STATE = CONF + "/agent-skills-update/"   # and the marketplace's name. next: not before this time; done: the commit handled last; SESSION.json: versions it heard of
NO_QUESTIONS = {"GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "", "SSH_ASKPASS_REQUIRE": "never", "GCM_INTERACTIVE": "never"}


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


def is_on(variable):
    return os.environ.get(variable, "").lower() not in ("", "0", "false", "no", "off")


def wanted(name):
    """The marketplace's source when auto-update is on for it, else None."""
    off = any(is_on(k) for k in ("DISABLE_UPDATES", "DISABLE_AUTOUPDATER", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"))
    known = read(CONF + "/plugins/known_marketplaces.json").get(name) or {}
    mine = (read(CONF + "/settings.json").get("extraKnownMarketplaces") or {}).get(name) or {}
    on = mine.get("autoUpdate", known.get("autoUpdate"))
    return known.get("source") if on is True and (not off or is_on("FORCE_AUTOUPDATE_PLUGINS")) else None


def installed(name):
    """(plugin, entry) of every install from this marketplace."""
    for key, entries in (read(CONF + "/plugins/installed_plugins.json").get("plugins") or {}).items():
        if key.endswith("@" + name):
            for e in entries:
                yield key[:-len(name) - 1], e


def due():
    wait = float(text("next") or 0) - time.time()
    return not 0 < wait <= AFTER_FAILURE_S   # longer: the clock was set back


def check(name, source):
    with open(STATE + "/lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)   # another session is at it: BlockingIOError, the end
        if not due():
            return
        write("next", str(time.time() + AFTER_FAILURE_S))   # stands when anything below fails or is killed
        url = "https://github.com/%s" % source["repo"] if source["source"] == "github" else source["url"]
        run = lambda *a, t=120, **k: subprocess.run(a, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=t, check=True, **k).stdout
        newest = run("git", "ls-remote", "--exit-code", "--", url, source.get("ref") or "HEAD", t=20, env={**os.environ, **NO_QUESTIONS}).split()[0]
        if newest != text("done"):
            claude = shutil.which("claude") or os.environ["CLAUDE_CODE_EXECPATH"]
            run(claude, "plugin", "marketplace", "update", name)
            known = read(CONF + "/plugins/known_marketplaces.json").get(name) or {}
            offers = {p.get("name") for p in read("%s/.claude-plugin/marketplace.json" % known.get("installLocation")).get("plugins") or []}
            failed = []
            for plugin, e in list(installed(name)):
                if offers and plugin not in offers or e.get("projectPath") and not os.path.isdir(e["projectPath"]):
                    continue   # taken out of the marketplace, or the project is gone: there is nothing to update
                try:
                    run(claude, "plugin", "update", "%s@%s" % (plugin, name), "--scope", e["scope"], cwd=e.get("projectPath") or CONF)
                except (subprocess.SubprocessError, OSError) as x:
                    failed.append("%s: %s" % (plugin, getattr(x, "stderr", None) or x))
            if failed:
                raise RuntimeError("\n".join(failed))
            write("done", newest)
        write("next", str(time.time() + EVERY_S))
        with contextlib.suppress(FileNotFoundError):
            os.unlink(STATE + "/last-error")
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
    if asked or not heard:   # a restart (SessionStart of the same session) leaves the news for the next message
        write(file, json.dumps(now))
    new = [(p, heard[p], v) for p, v in sorted(now.items()) if asked and p in heard and heard[p] != v]
    files = [f for p, _, _ in new for f in sorted(glob.glob(glob.escape(where[p]) + "/skills/*/SKILL.md"))]
    if not files:
        return None
    short = "外掛已更新：" + "、".join("%s %s → %s" % n for n in new)
    return {"systemMessage": short, "hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext":
            short + "。這段對話讀過的 skill 內容還是舊版。以下是新版的檔案：讀過、之後還會用到的，開始下一件工作前重讀；"
            "還沒用過的現在不用讀，第一次用到時以列出的檔案為準；做到一半的工作照原來的版本做完。\n" + "\n".join(files)}}


def main():
    global STATE
    name = shop() if os.environ.get("AGENT_SKILLS_UPDATE", "").lower() != "off" else None
    source = wanted(name) if name else None
    if not source:
        return
    STATE += name
    os.makedirs(STATE, mode=0o700, exist_ok=True)
    if sys.argv[1:] == ["--check"]:
        try:
            return check(name, source)
        except BlockingIOError:
            return
        except Exception as x:
            return write("last-error", "%s %s\n%s\n" % (time.strftime("%FT%T%z"), x, getattr(x, "stderr", None) or ""))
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
