#!/usr/bin/env python3
"""Set up Codex for projects that are worked on with Claude Code and lean-dev-flow. Shows what it would add; --write adds it.

usage: scripts/codex_setup.py [--network] [--write] PROJECT...

What it adds to ~/.codex/config.toml (CODEX_HOME counts), and only what is not there:
  - Codex reads CLAUDE.md where a folder has no AGENTS.md
  - a permission profile "dev", the default one: git and lane.sh work in the PROJECTs named. .git/hooks and .git/config stay
    read only: what is written there would run outside the sandbox the next time the user runs git. So do the .claude/ of the
    PROJECTs, and what git hooks link to. A lane that changes one of them is merged by the user, outside the sandbox
  - the status line shows how much of the 5 hours and of the week is left
  - --network: commands may open ports and reach the internet (many tests need a port)
To ~/.codex/hooks.json: a copy of scripts/claude_rules.py in ~/.codex (run this again to renew it), so that the hooks and deny rules in the .claude/ of the PROJECTs, and
those of ~/.claude, also hold in Codex. Codex asks once whether to trust it, and again when the PROJECTs change.
Nothing else in the files changes, and what was there before the first time is kept beside them (….before-codex-setup). A config.toml with another sandbox
setting (sandbox_mode, another default_permissions) is left alone: only one of the two can hold."""
import argparse, difflib, json, os, pathlib, re, shlex, shutil, subprocess, sys, tomllib

import claude_rules

OTHER = ("sandbox_mode", "sandbox_workspace_write")
DOCS = "project_doc_fallback_filenames"
LINE = ["model-with-reasoning", "current-dir", "context-remaining", "five-hour-limit", "weekly-limit"]
SOURCE = pathlib.Path(__file__).resolve().parent / "claude_rules.py"
HOME = pathlib.Path(os.environ.get("CODEX_HOME") or pathlib.Path.home() / ".codex")
RULES = str(HOME / "claude_rules.py")      # not in the clone: Codex could write it there, and the clone may move


def git_folder(project):
    return claude_rules.git_folder(project) or sys.exit("%s: not a git repository" % project)


def linked(git, project):
    """the files of the project that git runs as hooks: Codex could write them, and the user's git runs them outside the sandbox"""
    path = subprocess.run(["git", "-C", project, "rev-parse", "--path-format=absolute", "--git-path", "hooks"], capture_output=True, text=True).stdout.strip()
    found = [os.path.realpath(path)] if path and path != git + "/hooks" else []
    for folder in {path, git + "/hooks"}:
        found += [os.path.realpath(e) for e in os.scandir(folder) if e.is_symlink() and e.is_file()] if os.path.isdir(folder) else []
    return sorted(p for p in set(found) if p.startswith(project + os.sep))


def plan(text, folders, lanes, network, keep=()):
    """the new text of config.toml, or a ValueError that says why it is left alone"""
    if "\r\n" in text:
        return plan(text.replace("\r\n", "\n"), folders, lanes, network, keep).replace("\n", "\r\n")
    want = tomllib.loads(text)
    for key in OTHER:
        if key in want:
            raise ValueError("%s is set: Codex takes that or a permission profile, not both. Remove it first" % key)
    if want.get("default_permissions", "dev") != "dev":
        raise ValueError("default_permissions is already %s: add the folders to that profile by hand" % json.dumps(want["default_permissions"]))
    top = []
    if DOCS not in want:
        want[DOCS] = ["CLAUDE.md"]
        top.append(DOCS + ' = ["CLAUDE.md"]')
    elif "CLAUDE.md" not in want[DOCS]:
        raise ValueError('%s is set without CLAUDE.md: add "CLAUDE.md" to it by hand' % DOCS)
    if "default_permissions" not in want:
        want["default_permissions"] = "dev"
        top.append('default_permissions = "dev"')
    dev = want.setdefault("permissions", {}).setdefault("dev", {})
    tables = [("permissions.dev", dev, {"extends": ":workspace"})]
    access = {lanes: "write"}
    for g in folders:
        access.update({g: "write", os.path.realpath(g + "/hooks"): "read", os.path.realpath(g + "/config"): "read"})      # no link: the sandbox refuses those
    access.update({p: "read" for p in keep})
    tables.append(("permissions.dev.filesystem", dev.setdefault("filesystem", {}), access))
    if network:
        tables.append(("permissions.dev.network", dev.setdefault("network", {}), {"enabled": True}))
    tui = want.setdefault("tui", {})
    if "status_line" not in tui:
        tables.append(("tui", tui, {"status_line": LINE}))
    for name, have, add in tables:
        for key, value in add.items():
            if have.get(key, value) != value:
                raise ValueError("[%s] already has %s = %s: change it by hand" % (name, key, json.dumps(have[key])))
        new = {k: v for k, v in add.items() if k not in have}
        have.update(new)
        lines = "".join("%s = %s\n" % (k if re.fullmatch(r"\w+", k) else json.dumps(k, ensure_ascii=False), json.dumps(v)) for k, v in new.items())
        if lines:
            head = re.compile(r"(?m)^\[%s\][ \t]*(#.*)?\n" % re.escape(name))
            text += "" if not text or text.endswith("\n") else "\n"
            text, n = head.subn(lambda m: m[0] + lines, text, count=1)
            if not n:
                text += "%s[%s]\n%s" % ("\n" if text else "", name, lines)
    if top:
        text = "\n".join(top) + "\n" + ("\n" if text else "") + text
    try:
        same = tomllib.loads(text) == want
    except tomllib.TOMLDecodeError:
        same = False
    if not same:
        raise ValueError("config.toml is written in a form this script cannot add to: add it by hand (references/other-agents.md of lean-dev-flow)")
    return text


def named(text):
    """the projects that hooks.json names already"""
    for g in (json.loads(text) if text.strip() else {}).get("hooks", {}).get("PreToolUse", []):
        for h in g["hooks"]:
            words = shlex.split(h.get("command", ""))
            if RULES in words:
                return words[words.index(RULES) + 1:]
    return []


def plan_hooks(text, projects):
    """the new text of hooks.json: one entry that names these projects and those it had"""
    hooks = json.loads(text) if text.strip() else {}
    groups = hooks.setdefault("hooks", {}).setdefault("PreToolUse", [])
    mine = [h for g in groups for h in g["hooks"] if RULES in shlex.split(h.get("command", ""))]
    if not mine:
        mine = [{"type": "command", "command": "", "timeout": 60}]
        groups.append({"matcher": "Bash", "hooks": mine})
    had = [p for p in named(text) if p in projects]
    command = shlex.join(["python3", "-I", RULES] + had + [p for p in projects if p not in had])
    if mine[0]["command"] == command:
        return text
    mine[0]["command"] = command
    return json.dumps(hooks, indent=2, ensure_ascii=False) + "\n"


def write(path, text):
    mode = 0o600
    os.makedirs(path.parent, exist_ok=True)
    if path.exists():
        mode = path.stat().st_mode & 0o7777
    before = str(path) + ".before-codex-setup"
    if path.name != "claude_rules.py" and not os.path.exists(before):
        shutil.copy2(path, before) if path.exists() else open(before, "w").close()
    tmp = "%s.%d" % (path, os.getpid())
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8", newline="") as f:
        f.write(text)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--network", action="store_true")
    ap.add_argument("project", nargs="+")
    a = ap.parse_args()
    home = HOME
    lanes = str(pathlib.Path(os.environ.get("XDG_CACHE_HOME") or pathlib.Path.home() / ".cache", "lanes"))
    git = [git_folder(p) for p in a.project]
    projects = [os.path.dirname(g) if os.path.basename(g) == ".git" else os.path.realpath(p) for g, p in zip(git, a.project)]
    try:
        had = (home / "hooks.json").read_text(encoding="utf-8") if (home / "hooks.json").exists() else ""
        more = [p for p in named(had) if p not in projects]
        for p in [p for p in more if not claude_rules.git_folder(p)]:
            print("%s was named before and is no repository any more: left out" % p)
            more.remove(p)
        projects += more
    except (ValueError, TypeError, AttributeError, KeyError) as e:
        sys.exit("%s left alone, nothing was written: %s" % (home / "hooks.json", e))
    keep = [x for p in projects for x in [os.path.realpath(p + "/.claude")] + linked(git_folder(p), p)]
    changes = []
    rules = SOURCE.read_text(encoding="utf-8")
    for name, new in (("config.toml", lambda old: plan(old, git, lanes, a.network, keep)), ("claude_rules.py", lambda old: rules),
                      ("hooks.json", lambda old: plan_hooks(old, projects))):
        path = (home / name).resolve()
        old = ""
        if path.exists():
            with open(path, encoding="utf-8", newline="") as f:
                old = f.read()
        try:
            changes.append((path, old, new(old)))
        except (ValueError, TypeError, AttributeError, KeyError) as e:
            sys.exit("%s left alone, nothing was written: %s" % (path, e))
    changes = [c for c in changes if c[1] != c[2]]
    for path, old, new in changes:
        if path.name == "claude_rules.py":
            print("%s: a copy of %s\n" % (path, SOURCE))
            continue
        print("".join(difflib.unified_diff(old.splitlines(True), new.splitlines(True), str(path), "new")))
    for p in projects + [str(pathlib.Path.home())]:
        other = claude_rules.read(p)[2]
        for x in [x for x in other if not x.startswith("deny mcp__")]:
            print("NOT in Codex: %s/.claude: %s" % (p, x))
        if any(x.startswith("deny mcp__") for x in other):
            print("NOT in Codex: %s/.claude: the deny rules for mcp__ tools" % p)
    if not changes:
        print("%s: nothing to add" % home)
        return
    print("""Before you say yes:
  - the profile holds for every project, not only these: all lanes under %s can be written
  - Codex can change the whole git history of these projects (.git), but not .git/hooks and .git/config.
    That stops accidents, not an attack: who can write .git can still make a git that you run outside the sandbox run a command,
    and so can who writes a script of the project that you or a git hook run
  - the hooks in .claude/ run in a sandbox that can only read: one that writes a file or needs the network
    fails, and then the command is refused. Codex can still change the script of a hook and so switch that rule off""" % lanes)
    if a.network:
        print("  - commands can reach the internet without asking, so also send away what they can read")
    else:
        print("  - commands cannot open a port or reach the internet: tests that need it fail (--network allows it)")
    if not a.write:
        print("Nothing was written. To add it: the same command with --write")
        return
    for folder in [lanes] + [p for p in keep if not os.path.exists(p)]:      # else the sandbox puts an empty file there, and git add takes it
        os.makedirs(folder, exist_ok=True)
    for path, _, new in changes[::-1]:       # the rules first: never a wider sandbox without them
        write(path, new)
        print("wrote %s" % path)
    print("it holds from the next conversation in Codex, which asks whether to trust the hook")


if __name__ == "__main__":
    main()
