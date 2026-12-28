#!/usr/bin/env python3
"""Keeps the temporary files of Claude Code out of memory.

Claude Code puts the scratch files and the task output of every session under /tmp. Where /tmp is in memory (tmpfs, the
default of Debian 13 and Fedora), a few copies of node_modules fill it, and programs of other sessions are killed. At
SessionStart, on Linux:
  - where /tmp is a tmpfs and the user never set CLAUDE_CODE_TMPDIR, sets it in the env of the user's settings.json to
    ~/.cache/claude-scratch, on the disk. Sessions started after that use it. Not done where that is a tmpfs too, or has
    less than 5 GB free;
  - once a day, deletes there the folder of each session of which neither a file nor the transcript changed for 7 days:
    a disk, unlike /tmp, is never emptied by a restart. Nothing outside that folder is ever deleted.
Off: AGENT_SKILLS_SCRATCH=off (a CLAUDE_CODE_TMPDIR of your own is always left alone). Anything unexpected means silence."""
import contextlib, glob, json, os, re, shutil, sys, time

KEEP_S, DAY_S, FREE = 7 * 86400, 86400, 5 * 10**9
SESSION = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")


def in_memory(path, mounts="/proc/mounts"):
    """Whether the path, or the folder that it would be made in, is on a tmpfs."""
    path, best = os.path.realpath(path), ("", "")
    with open(mounts, encoding="utf-8") as f:
        for line in f:
            at, kind = line.split()[1:3]
            at = at.replace("\\040", " ")
            if (path + "/").startswith(at.rstrip("/") + "/") and len(at) >= len(best[0]):
                best = at, kind
    return best[1] in ("tmpfs", "ramfs")


def move(settings_file, root):
    """Set CLAUDE_CODE_TMPDIR unless the user did; a settings file that cannot be read is left alone."""
    settings_file, settings = os.path.realpath(settings_file), {}   # it may be a link into a dotfiles repository
    if os.path.exists(settings_file):
        with open(settings_file, encoding="utf-8") as f:
            settings = json.loads(f.read().strip() or "{}")
    env = settings.setdefault("env", {})
    if "CLAUDE_CODE_TMPDIR" in env:
        return
    os.makedirs(root, mode=0o700, exist_ok=True)
    if shutil.disk_usage(root).free < FREE:
        return
    env["CLAUDE_CODE_TMPDIR"] = root
    tmp = "%s.%d.tmp" % (settings_file, os.getpid())
    try:
        with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:   # it may hold keys
            f.write(json.dumps(settings, indent=2, ensure_ascii=False) + "\n")
        if os.path.exists(settings_file):
            shutil.copymode(settings_file, tmp)
        os.replace(tmp, settings_file)
    finally:
        with contextlib.suppress(OSError):
            os.unlink(tmp)


def newest(folder):
    """When something in the folder last changed. Links are not followed."""
    last = os.lstat(folder).st_mtime
    for at, dirs, files in os.walk(folder):
        for name in dirs + files:
            with contextlib.suppress(FileNotFoundError):
                last = max(last, os.lstat(os.path.join(at, name)).st_mtime)
    return last


def clean(root, conf, current, now):
    stamp = os.path.join(root, "cleaned")
    if not os.path.isdir(root) or os.path.exists(stamp) and now - os.path.getmtime(stamp) < DAY_S:
        return
    with open(stamp, "w"):
        pass
    root = os.path.realpath(root)
    for folder in glob.glob(glob.escape(root) + "/claude-*/*/*"):
        name = os.path.basename(folder)
        if not SESSION.fullmatch(name) or name == current or os.path.realpath(folder) != folder or not os.path.isdir(folder):
            continue
        talks = glob.glob(glob.escape(conf) + "/projects/*/" + name + ".jsonl")
        if now - max([newest(folder), *map(os.path.getmtime, talks)]) > KEEP_S:
            shutil.rmtree(folder, ignore_errors=True)


def main(tmp="/tmp"):
    if os.environ.get("AGENT_SKILLS_SCRATCH", "").lower() == "off" or not sys.platform.startswith("linux"):
        return
    call = json.load(sys.stdin)
    conf = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
    root = os.path.expanduser("~/.cache/claude-scratch")
    if "CLAUDE_CODE_TMPDIR" not in os.environ and in_memory(tmp) and not in_memory(root):
        move(os.path.join(conf, "settings.json"), root)
    clean(root, conf, call.get("session_id"), time.time())


if __name__ == "__main__":
    with contextlib.suppress(Exception):
        main()
