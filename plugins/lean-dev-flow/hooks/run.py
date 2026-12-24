#!/usr/bin/env python3
"""Runs the hooks of this plugin for one event: hooks.json registers each event once, and this table says which hook runs
for which tool. hooks.json starts the copy of this file in the newest installed version (see the launcher there), so a
changed or added hook works in open sessions without a restart. Only a new event in hooks.json needs one.

    run.py EVENT < the call as Claude Code sends it

The hook runs in this process with the same input, as if it were started alone. Anything unexpected means it says nothing;
it never fails."""
import contextlib, io, json, os, re, runpy, sys

HERE = os.path.dirname(os.path.abspath(__file__))
# event: [(tool names, or for SessionStart the sources, as a regular expression), hook]
TABLE = {
    "PreToolUse": [("Bash", "wait_guard"), ("SubagentHandback", "handback_guard"), ("Agent", "dispatch_guard")],
    "SessionStart": [("startup|resume|clear", "stale_skill")],
}


def wanted(event, call):
    """The hook for this call, or None. One at most: a second one for the same tool would need their answers merged."""
    what = call.get("source" if event == "SessionStart" else "tool_name") or ""
    return next((hook for match, hook in TABLE.get(event, []) if re.fullmatch(match, str(what))), None)


def main():
    data = sys.stdin.read()
    hook = wanted(sys.argv[1], json.loads(data))
    if hook:
        sys.path.insert(0, HERE)
        sys.stdin = io.StringIO(data)
        runpy.run_path(os.path.join(HERE, hook + ".py"), run_name="__main__")


if __name__ == "__main__":
    with contextlib.suppress(Exception, SystemExit):
        main()
    sys.exit(0)
