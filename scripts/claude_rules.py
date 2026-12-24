#!/usr/bin/env python3
"""A PreToolUse hook of Codex that keeps to the rules of Claude Code: before each command it asks the hooks and the deny
rules in ~/.claude/settings.json, and in the PROJECTs named also those in the project's .claude/. So there is one copy of the rules.

usage (scripts/codex_setup.py copies this to ~/.codex and names it in hooks.json there): claude_rules.py PROJECT...   the event comes on stdin

A hook of Codex runs outside its sandbox, and Codex can write the scripts of a project. So each hook of Claude Code runs in a sandbox
that can only read, without network: a changed one can let a command through, but do nothing itself. One that fails in any way refuses
the command, also where Claude Code would go on: it may have failed because it could not write.
Covers what Claude Code calls Bash. Rules for other tools (Edit, Read, mcp__…) are not looked at. Exit 2 refuses the command, also where
Claude Code would ask the user: Codex cannot ask here. A deny rule stops what is typed by mistake, not somebody who hides a command (eval, a variable, a script);
a command in a quoted text counts too."""
import json, os, pathlib, re, signal, subprocess, sys, time

CUT = re.compile(r"&&|\|\||[;|&\n(){}`]")
BEFORE = re.compile(r"(?:(?:\w+=\S*|if|then|else|do|while|until|!|time|nohup|env|exec|command|builtin|sudo|nice|xargs|setsid|stdbuf|timeout|-\S+|\d+[smh]?)\s+)+")
SANDBOX = ["codex", "sandbox", "-P", ":read-only"]
SECONDS = 50        # for all hooks together; codex_setup.py gives Codex 60, and a hook that Codex stops does not refuse


def git_folder(folder):
    r = subprocess.run(["git", "-C", folder, "rev-parse", "--path-format=absolute", "--git-common-dir"], capture_output=True, text=True)
    return r.stdout.strip()


def for_commands(matcher):
    return matcher in (None, "", "*") or "Bash" in re.split(r"[\s,|]+", matcher) or bool(re.fullmatch(matcher, "Bash"))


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
        other += ["ask " + rule for rule in s.get("permissions", {}).get("ask", [])]
        for rule in s.get("permissions", {}).get("deny", []):
            m = re.fullmatch(r"Bash(?:\((.*)\))?", rule, re.S)
            if m:
                deny.append(m[1] or "*")
            else:
                other.append("deny " + rule)
    return hooks, deny, other


def denied(command, patterns):
    """the first pattern that the command, or one part of it between && ; | …, fits"""
    parts = [" ".join(p.split()) for p in [command] + CUT.split(command)]
    parts += [BEFORE.sub("", p, count=1) for p in parts if BEFORE.match(p)]
    for pattern in patterns:
        glob = pattern[:-2] + " *" if pattern.endswith(":*") else pattern
        fits = re.compile(".*".join(map(re.escape, glob.split("*"))), re.S)
        if any(fits.fullmatch(p) or (glob.endswith(" *") and p == glob[:-2]) for p in parts):
            return pattern
    return None


def refusal(hook, cwd, project, event, end):
    """why this hook refuses the command, or None"""
    left = end - time.monotonic()
    command = [hook["command"], *hook["args"]] if "args" in hook else ["sh", "-c", hook["command"]]
    if "args" in hook:
        command = [c.replace("${CLAUDE_PROJECT_DIR}", project) for c in command]
    p = subprocess.Popen(SANDBOX + ["sh", "-c", 'echo started; exec "$@"', "sh", *command], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, text=True, cwd=cwd, start_new_session=True, env={**os.environ, "CLAUDE_PROJECT_DIR": project})
    try:
        out, err = p.communicate(event, timeout=max(0.01, min(left, hook.get("timeout", 60))))
        code = p.returncode
        if not out.startswith("started\n"):
            return "a hook of Claude Code could not run in the sandbox: " + err.strip()
        out = out[8:]
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL)        # with what it started: that may hold the pipe open
        p.communicate()
        if time.monotonic() >= end:
            return "the hooks took more than %d seconds: %s" % (SECONDS, hook["command"])
        code, out, err = 124, "", ""
    if code:
        return err.strip() or "refused by a hook (%s): %s" % ("timeout" if code == 124 else "exit %d" % code, hook["command"])
    try:
        said = json.loads(out)
        inner = said.get("hookSpecificOutput", {})
        if inner.get("permissionDecision") in ("deny", "ask") or said.get("decision") == "block" or said.get("continue") is False:
            return inner.get("permissionDecisionReason") or said.get("reason") or said.get("stopReason") or "refused by " + hook["command"]
    except (ValueError, AttributeError):
        pass
    return None


def main(projects):
    raw = sys.stdin.read()
    event, end = json.loads(raw), time.monotonic() + SECONDS
    if event.get("tool_name") != "Bash":
        return None
    command, cwd = event["tool_input"]["command"], event.get("cwd") or os.getcwd()
    here = git_folder(cwd)
    if not here and projects and any((d / ".git").exists() for d in [pathlib.Path(cwd), *pathlib.Path(cwd).parents]):
        return "git cannot say which repository %s is, so not which rules hold" % cwd
    found = [(cwd, *read(pathlib.Path.home())[:2])]
    found += [(p, *read(p)[:2]) for p in projects if (here and git_folder(p) == here) or (cwd + os.sep).startswith(p + os.sep)
              or re.search(r"(?:/|\bcd\s+[\"']?|-C\s*[\"']?)%s(?![\w.-])" % re.escape(os.path.basename(p)), command)]        # as in cd ~/code/NAME, git -C ../NAME
    for project, _, _ in found[1:]:     # gone after a checkout or git clean: the sandbox would put an empty file there, and git add takes it
        if os.path.isdir(project) and not os.path.lexists(project + "/.claude"):
            os.makedirs(project + "/.claude", exist_ok=True)
    for project, hooks, deny in found:
        rule = denied(command, deny)
        if rule:
            return "Bash(%s) is a deny rule of %s/.claude" % (rule, project)
        for hook in hooks:
            why = refusal(hook, cwd, project, raw, end)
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
