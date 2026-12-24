#!/usr/bin/env python3
"""A PreToolUse hook of Codex that keeps to the rules of Claude Code: before each command it asks the hooks in ~/.claude/settings.json,
and in the PROJECTs named also those in the project's .claude/ and its deny rules for commands. So there is one copy of the rules.

usage (scripts/codex_setup.py writes it into ~/.codex/hooks.json): claude_rules.py PROJECT...   the event comes on stdin

Only the PROJECTs named: a hook runs outside the sandbox, and a repository that was only downloaded must not get to run one.
Covers what Claude Code calls Bash. Rules for other tools (Edit, Read, mcp__…) are not looked at. Exit 2 refuses the command, also where
Claude Code would ask the user: Codex cannot ask here. A hook that fails in another way is skipped, as Claude Code does, but for one
with "onFailure": "block". A deny rule stops what is typed by mistake, not somebody who hides a command (eval, a variable, a script)."""
import json, os, pathlib, re, subprocess, sys, time

CUT = re.compile(r"&&|\|\||[;|&\n(){}`]")
BEFORE = re.compile(r"(?:(?:\w+=\S*|if|then|else|do|while|until|!|time|nohup|env|exec|command|builtin|sudo|nice|xargs|setsid|stdbuf|timeout|-\S+|\d+[smh]?)\s+)+")
SECONDS = 50        # for all hooks together; codex_setup.py gives Codex 60, and a hook that Codex stops does not refuse


def git_folder(folder):
    r = subprocess.run(["git", "-C", folder, "rev-parse", "--path-format=absolute", "--git-common-dir"], capture_output=True, text=True)
    return r.stdout.strip()


def for_commands(matcher):
    return matcher in (None, "", "*") or bool(re.fullmatch(matcher, "Bash"))


def read(folder):
    """(command hooks, deny patterns, everything else that this does not cover) of the settings in folder/.claude"""
    hooks, deny, other = [], [], []
    for name in ("settings.json", "settings.local.json"):
        path = pathlib.Path(folder, ".claude", name)
        if not path.exists():
            continue
        s = json.loads(path.read_text(encoding="utf-8"))
        for event, groups in s.get("hooks", {}).items():
            for g in groups:
                for h in g.get("hooks", []):
                    if event == "PreToolUse" and h.get("type") == "command" and for_commands(g.get("matcher")):
                        hooks.append(h)
                    else:
                        other.append("hook %s %s" % (event, g.get("matcher", "")))
        for rule in s.get("permissions", {}).get("deny", []):
            m = re.fullmatch(r"Bash(?:\((.*)\))?", rule, re.S)
            if m:
                deny.append(m[1] or "*")
            else:
                other.append("deny " + rule)
    return hooks, deny, other


def scripts(folder):
    """the files in the folder that its command hooks name"""
    found = set()
    for h in read(folder)[0]:
        text = re.sub(r"\$\{?CLAUDE_PROJECT_DIR\b\}?", lambda m: folder, h["command"])
        # as words, as they are in quotes, and without the quotes: a path may have a space, be inside sh -c '...' or half in quotes
        words = re.split(r"[\s;&|()<>=`]+", re.sub(r"[\"']", "", text)) + re.split(r"[\s;&|()<>=`\"']+", text) + re.split(r"[\"']", text)
        for w in words:
            p = os.path.realpath(os.path.join(folder, w))
            if os.path.isfile(p) and p.startswith(os.path.realpath(folder) + os.sep):
                found.add(p)
    return sorted(found)


def denied(command, patterns):
    """the first pattern that the command, or one part of it between && ; | …, fits"""
    parts = [command.strip()] + [p.strip() for p in CUT.split(command)]
    parts += [BEFORE.sub("", p, count=1) for p in parts if BEFORE.match(p)]
    for pattern in patterns:
        glob = pattern[:-2] + "*" if pattern.endswith(":*") else pattern
        fits = re.compile(".*".join(map(re.escape, glob.split("*"))), re.S)
        if any(fits.fullmatch(p) or (glob.endswith(" *") and p == glob[:-2]) for p in parts):
            return pattern
    return None


def refusal(hook, project, event, end):
    """why this hook refuses the command, or None"""
    left = end - time.monotonic()
    try:        # PYTHONSAFEPATH: a json.py put beside the script is not what "import json" finds
        r = subprocess.run(["sh", "-c", hook["command"]], input=event, cwd=project, capture_output=True, text=True, timeout=max(0.01, min(left, hook.get("timeout", 60))),
                           env={**os.environ, "CLAUDE_PROJECT_DIR": project, "PYTHONSAFEPATH": "1"})
        code, out, err = r.returncode, r.stdout, r.stderr
    except subprocess.TimeoutExpired:
        if time.monotonic() >= end:
            return "the hooks took more than %d seconds: %s" % (SECONDS, hook["command"])
        code, out, err = 124, "", "timeout"
    if code == 2 or (code and hook.get("onFailure") == "block"):
        return err.strip() or "refused by " + hook["command"]
    try:
        said = json.loads(out)
        inner = said.get("hookSpecificOutput", {})
        if not code and (inner.get("permissionDecision") in ("deny", "ask") or said.get("decision") == "block" or said.get("continue") is False):
            return inner.get("permissionDecisionReason") or said.get("reason") or said.get("stopReason") or "refused by " + hook["command"]
    except (ValueError, AttributeError):
        pass
    return None


def main(projects):
    raw = sys.stdin.read()
    event, end = json.loads(raw), time.monotonic() + SECONDS
    if event.get("tool_name") != "Bash":
        return None
    command, cwd = event["tool_input"]["command"], os.path.realpath(event.get("cwd") or os.getcwd())
    here = git_folder(cwd)
    found = [(str(pathlib.Path.home()), read(pathlib.Path.home())[0], [])]
    found += [(p, *read(p)[:2]) for p in projects if (here and git_folder(p) == here) or (cwd + os.sep).startswith(p + os.sep)
              or re.search(r"(?<![\w-])%s(?![\w-])" % re.escape(os.path.basename(p)), command)]        # by its name: cd ~/code/NAME, git -C ../NAME
    config = pathlib.Path(os.environ.get("CODEX_HOME") or pathlib.Path.home() / ".codex", "config.toml")
    guarded = config.read_text(encoding="utf-8") if config.exists() else ""
    for project, _, _ in found[1:]:
        for p in [project + "/.claude"] + scripts(project):
            if json.dumps(p, ensure_ascii=False) + ' = "read"' not in guarded:
                return "%s runs outside the sandbox and Codex can write it: the user must run scripts/codex_setup.py --write %s again" % (p, project)
    for project, hooks, deny in found:
        rule = denied(command, deny)
        if rule:
            return "Bash(%s) is a deny rule of %s/.claude" % (rule, project)
        for hook in hooks:
            why = refusal(hook, project, raw, end)
            if why:
                return why
    return None


if __name__ == "__main__":
    try:
        why = main(sys.argv[1:])
    except Exception as e:      # rules that cannot be read may refuse this very command
        why = "claude_rules.py could not read the rules: %s: %s" % (type(e).__name__, e)
    if why:
        print(why, file=sys.stderr)
        sys.exit(2)
