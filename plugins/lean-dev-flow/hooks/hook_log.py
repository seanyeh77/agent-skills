"""Runs a hook's main() and, when the hook said something, adds one line to a log on this machine, so that a review can
count how often each hook refused or reminded (scripts/skill_usage.py in the repository reads it).

A line is: time (UTC), hook, what it did (deny or say), session id. Never what was said or what the call held.
The log is ${CLAUDE_CONFIG_DIR:-~/.claude}/lean-dev-flow-hooks.log; LEAN_DEV_FLOW_LOG=off turns it off, LEAN_DEV_FLOW_LOG=PATH
writes elsewhere. Anything unexpected means no line; the hook's own answer always goes out, and it never fails."""
import contextlib, datetime, io, json, os, re, sys

MAX = 1_000_000   # bytes; past this it becomes NAME.old, and the .old before it is gone
OFF = ("off", "0", "false", "no")


def path():
    where = os.environ.get("LEAN_DEV_FLOW_LOG", "").strip()
    if where.lower() in OFF or (where and not os.path.isabs(where)):
        return None   # a relative path would write into the user's project
    return where or os.path.join(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude"),
                                 "lean-dev-flow-hooks.log")


def kind(out):
    d = json.loads(out)
    h = d.get("hookSpecificOutput") or {}
    return "deny" if h.get("permissionDecision") == "deny" else "say" if h.get("additionalContext") or d.get("systemMessage") else None


def note(hook, what, session):
    p = path()
    if not p or not what:
        return
    session = re.sub(r"[^\w-]", "", str(session or ""))[:64] or "-"
    line = "%s %s %s %s\n" % (datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), hook, what, session)
    with contextlib.suppress(OSError):   # no log yet
        if os.path.getsize(p) > MAX and not os.path.islink(p):
            os.replace(p, p + ".old")
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as f:
        f.write(line)


def run(hook, main, switch):
    """Call main() with the same stdin unless the variable called switch is off, pass its output through, log what it did. Exits 0."""
    data = sys.stdin.read()
    sys.stdin = io.StringIO(data)
    out = io.StringIO()
    with contextlib.suppress(Exception), contextlib.redirect_stdout(out):
        if os.environ.get(switch, "").strip().lower() not in OFF:
            main()
    text = out.getvalue()
    print(text, end="", flush=True)
    with contextlib.suppress(Exception):   # also when it said nothing, which is no JSON
        note(hook, kind(text), json.loads(data).get("session_id"))
    sys.exit(0)
