#!/usr/bin/env python3
"""Runs the hooks of this plugin for one event: hooks.json registers each event once, and this table says which hook runs
for which tool. hooks.json starts the copy of this file in the newest installed version (see the launcher there), so a
changed or added hook works in open sessions without a restart. Only a new event in hooks.json needs one.

    run.py EVENT < the call as Claude Code sends it

Each hook runs in this process with the same input, as if it were started alone; their answers are merged into one:
a refusal (deny before ask, or block) carries every refusing hook's reason and the others' reminders, otherwise every
reminder is kept. Anything unexpected means it says nothing; it never fails."""
import contextlib, io, json, os, re, runpy, sys

HERE = os.path.dirname(os.path.abspath(__file__))
# event: [(tool names, or for SessionStart the sources, as a regular expression; None for all), hook]
TABLE = {
    "PreToolUse": [("Bash", "wait_guard"), ("SubagentHandback", "handback_guard"), ("Agent", "dispatch_guard"),
                   ("Edit|Write|NotebookEdit|Bash", "coordinator_guard")],
    "PostToolUse": [(None, "context_nudge")],
    "SessionStart": [("startup|resume|clear", "stale_skill")],
    "Stop": [(None, "plain_ask")],
}


def wanted(event, call):
    what = call.get("source" if event == "SessionStart" else "tool_name") or ""
    return [hook for match, hook in TABLE.get(event, []) if match is None or re.fullmatch(match, str(what))]


def one(hook, data):
    """The hook's answer as a dict, or None."""
    out, env, argv = io.StringIO(), dict(os.environ), sys.argv[:]
    sys.stdin = io.StringIO(data)
    try:
        with contextlib.redirect_stdout(out):
            runpy.run_path(os.path.join(HERE, hook + ".py"), run_name="__main__")
    except BaseException:   # the hooks end with sys.exit(0)
        pass
    finally:   # the next hook starts as if it ran alone
        sys.stdin, sys.argv = sys.__stdin__, argv
        if os.environ != env:
            os.environ.clear()
            os.environ.update(env)
    try:
        answer = json.loads(out.getvalue() or "null")
    except ValueError:
        return None
    return answer if isinstance(answer, dict) else None


def merge(event, answers):
    said = [s for a in answers for s in [(a.get("hookSpecificOutput") or {}).get("additionalContext")] if s]
    shown = [a["systemMessage"] for a in answers if a.get("systemMessage")]
    out = {}
    blocks = [a.get("reason") or "" for a in answers if a.get("decision") == "block"]
    if blocks:
        out = {"decision": "block", "reason": "\n\n".join(blocks + said)}
    for kind in ("deny", "ask"):
        why = [h.get("permissionDecisionReason") or "" for a in answers for h in [a.get("hookSpecificOutput") or {}]
               if h.get("permissionDecision") == kind]
        if why and not out:
            out = {"hookSpecificOutput": {"hookEventName": event, "permissionDecision": kind,
                                          "permissionDecisionReason": "\n\n".join(why + said)}}
    if out:
        if shown:
            out["systemMessage"] = "\n".join(shown)
        return out
    if said:
        out["hookSpecificOutput"] = {"hookEventName": event, "additionalContext": "\n\n".join(said)}
    if shown:
        out["systemMessage"] = "\n".join(shown)
    return out or None


def main():
    event, data = sys.argv[1], sys.stdin.read()
    call = json.loads(data)
    if not isinstance(call, dict):
        return
    sys.path.insert(0, HERE)
    answers = [a for a in (one(h, data) for h in wanted(event, call)) if a]
    out = merge(event, answers)
    if out:
        sys.stdout = sys.__stdout__
        print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
