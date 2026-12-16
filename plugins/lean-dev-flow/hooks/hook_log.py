"""Runs a hook's main() and, when the hook said something, adds one line to a log on this machine, so that a review can
count how often each hook refused or reminded (scripts/skill_usage.py in the repository reads it).

A line is: time (UTC), hook, what it did (deny, block or say), session id. Never what was said or what the call held.
The log is ${CLAUDE_CONFIG_DIR:-~/.claude}/lean-dev-flow-hooks.log; LEAN_DEV_FLOW_LOG=off turns it off, LEAN_DEV_FLOW_LOG=PATH
writes elsewhere. Anything unexpected means no line; the hook's own answer always goes out, and it never fails."""
import contextlib, datetime, io, json, os, re, sys, tempfile

MAX = 1_000_000   # bytes; past this the oldest half is dropped


def path():
    where = os.environ.get("LEAN_DEV_FLOW_LOG", "").strip()
    if where.lower() in ("off", "0", "false", "no") or (where and not os.path.isabs(where)):
        return None   # a relative path would write into the user's project
    return where or os.path.join(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude"),
                                 "lean-dev-flow-hooks.log")


def kind(out):
    try:
        d = json.loads(out)
    except ValueError:
        return None
    h = d.get("hookSpecificOutput") or {}
    if h.get("permissionDecision") == "deny":
        return "deny"
    if d.get("decision") == "block":
        return "block"
    if h.get("additionalContext") or d.get("systemMessage"):
        return "say"
    return None


def note(hook, what, session):
    p = path()
    if not p or not what:
        return
    session = re.sub(r"[^\w-]", "", str(session or ""))[:64] or "-"
    line = "%s %s %s %s\n" % (datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), hook, what, session)
    try:
        if os.path.getsize(p) > MAX and not os.path.islink(p):
            with open(p, encoding="utf-8", errors="replace") as f:
                keep = f.readlines()
            fd, new = tempfile.mkstemp(dir=os.path.dirname(p), prefix=".lean-dev-flow-hooks.")   # 0600, a new name
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    f.writelines(keep[len(keep) // 2:])
                os.replace(new, p)   # a line another session adds meanwhile can be lost; it is a count, not a record
            finally:
                if os.path.exists(new):
                    os.unlink(new)
    except OSError:
        pass
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as f:
        f.write(line)


def run(hook, main):
    """Call main() with the same stdin, pass its output through, log what it did. Exits 0."""
    data = sys.stdin.read()
    sys.stdin = io.StringIO(data)
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            main()
    except Exception:
        pass
    text = out.getvalue()
    sys.stdout.write(text)
    sys.stdout.flush()
    try:
        session = (json.loads(data) or {}).get("session_id")
    except Exception:
        session = None
    try:
        note(hook, kind(text.strip()), session)
    except Exception:
        pass
    sys.exit(0)
