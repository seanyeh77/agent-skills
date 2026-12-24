#!/usr/bin/env python3
"""A PreToolUse hook of Codex that keeps to the rules of Claude Code: before each command it asks the hooks in ~/.claude/settings.json,
and in the PROJECTs named also those in the project's .claude/ and its deny rules for commands. So there is one copy of the rules.

usage (scripts/codex_setup.py writes it into ~/.codex/hooks.json): claude_rules.py PROJECT...   the event comes on stdin

Only the PROJECTs named: a hook runs outside the sandbox, and a repository that was only downloaded must not get to run one.
Covers what Claude Code calls Bash. Rules for other tools (Edit, Read, mcp__…) are not looked at. Exit 2 refuses the command. A hook
that fails in another way is skipped, as Claude Code does, but for one with "onFailure": "block"."""
import json, os, pathlib, re, subprocess, sys

CUT = re.compile(r"&&|\|\||[;|&\n]")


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


def denied(command, patterns):
    """the first pattern that the command, or one part of it between && ; | …, fits"""
    parts = [command.strip()] + [p.strip() for p in CUT.split(command)]
    for pattern in patterns:
        glob = pattern[:-2] + "*" if pattern.endswith(":*") else pattern
        fits = re.compile(".*".join(map(re.escape, glob.split("*"))), re.S)
        if any(fits.fullmatch(p) or (glob.endswith(" *") and p == glob[:-2]) for p in parts):
            return pattern
    return None


def refusal(hook, project, event):
    """why this hook refuses the command, or None"""
    try:
        r = subprocess.run(["sh", "-c", hook["command"]], input=event, capture_output=True, text=True, timeout=hook.get("timeout", 60),
                           env={**os.environ, "CLAUDE_PROJECT_DIR": project})
        code, out, err = r.returncode, r.stdout, r.stderr
    except subprocess.TimeoutExpired:
        code, out, err = 124, "", "timeout"
    if code == 2 or (code and hook.get("onFailure") == "block"):
        return err.strip() or "refused by " + hook["command"]
    try:
        said = json.loads(out)
        inner = said.get("hookSpecificOutput", {})
        if not code and (inner.get("permissionDecision") == "deny" or said.get("decision") == "block"):
            return inner.get("permissionDecisionReason") or said.get("reason") or "refused by " + hook["command"]
    except (ValueError, AttributeError):
        pass
    return None


def main(projects):
    raw = sys.stdin.read()
    event = json.loads(raw)
    if event.get("tool_name") != "Bash":
        return None
    cwd = event.get("cwd") or os.getcwd()
    here = git_folder(cwd)
    found = [(cwd, read(pathlib.Path.home())[0], [])]
    found += [(p, *read(p)[:2]) for p in projects if here and git_folder(p) == here]
    for project, hooks, deny in found:
        rule = denied(event["tool_input"]["command"], deny)
        if rule:
            return "Bash(%s) is a deny rule of %s/.claude" % (rule, project)
        for hook in hooks:
            why = refusal(hook, project, raw)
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
