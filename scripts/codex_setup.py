#!/usr/bin/env python3
"""Set up Codex for projects that are worked on with Claude Code and lean-dev-flow. Shows what it would add; --write adds it.

usage: scripts/codex_setup.py [--network] [--write] PROJECT...

What it adds to ~/.codex/config.toml (CODEX_HOME counts), and only what is not there:
  - Codex reads CLAUDE.md where a folder has no AGENTS.md
  - a permission profile "dev", the default one: git and lane.sh work in the PROJECTs named. .git/hooks and .git/config stay
    read only: what is written there would run outside the sandbox the next time the user runs git
  - --network: commands may open ports and reach the internet (many tests need a port)
Nothing else in the file changes, and the old one is kept beside it (config.toml.before-codex-setup). A file with another sandbox
setting (sandbox_mode, another default_permissions) is left alone: only one of the two can hold."""
import argparse, difflib, json, os, pathlib, re, shutil, subprocess, sys, tomllib

OTHER = ("sandbox_mode", "sandbox_workspace_write")
DOCS = "project_doc_fallback_filenames"


def git_folder(project):
    r = subprocess.run(["git", "-C", project, "rev-parse", "--path-format=absolute", "--git-common-dir"], capture_output=True, text=True)
    if r.returncode:
        sys.exit("%s: not a git repository" % project)
    return r.stdout.strip()


def plan(text, folders, lanes, network):
    """the new text of config.toml, or a ValueError that says why it is left alone"""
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
        access.update({g: "write", g + "/hooks": "read", g + "/config": "read"})
    tables.append(("permissions.dev.filesystem", dev.setdefault("filesystem", {}), access))
    if network:
        tables.append(("permissions.dev.network", dev.setdefault("network", {}), {"enabled": True}))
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


def not_carried_over(project):
    """what the project's Claude Code settings refuse, and Codex does not know about"""
    found = []
    for name in ("settings.json", "settings.local.json"):
        try:
            s = json.loads(pathlib.Path(project, ".claude", name).read_text(encoding="utf-8"))
            found += ["hook %s" % e for e in s.get("hooks", {})] + ["deny %s" % d for d in s.get("permissions", {}).get("deny", [])]
        except (OSError, ValueError, AttributeError):
            pass
    return found


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--network", action="store_true")
    ap.add_argument("project", nargs="+")
    a = ap.parse_args()
    path = pathlib.Path(os.environ.get("CODEX_HOME") or pathlib.Path.home() / ".codex", "config.toml").resolve()
    lanes = str(pathlib.Path(os.environ.get("XDG_CACHE_HOME") or pathlib.Path.home() / ".cache", "lanes"))
    old = path.read_text(encoding="utf-8") if path.exists() else ""
    try:
        new = plan(old, [git_folder(p) for p in a.project], lanes, a.network)
    except (ValueError, TypeError, AttributeError) as e:
        sys.exit("%s left alone: %s" % (path, e))
    if new == old:
        print("%s: nothing to add" % path)
    else:
        print("".join(difflib.unified_diff(old.splitlines(True), new.splitlines(True), str(path), "new")))
        print("""Before you say yes:
  - the profile holds for every project, not only these: all lanes under %s can be written
  - Codex can change the whole git history of these projects (.git), but not .git/hooks and .git/config""" % lanes)
        if a.network:
            print("  - commands can reach the internet without asking, so also send away what they can read")
        else:
            print("  - commands cannot open a port or reach the internet: tests that need it fail (--network allows it)")
    for p in a.project:
        for x in not_carried_over(p):
            print("NOT in Codex: %s: %s (from .claude/)" % (p, x))
    if new == old:
        return
    if not a.write:
        print("Nothing was written. To add it: the same command with --write")
        return
    os.makedirs(lanes, exist_ok=True)
    os.makedirs(path.parent, exist_ok=True)
    mode = 0o600
    if path.exists():
        mode = path.stat().st_mode & 0o7777
        shutil.copy2(path, str(path) + ".before-codex-setup")
    tmp = "%s.%d" % (path, os.getpid())
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
        f.write(new)
    os.chmod(tmp, mode)
    os.replace(tmp, path)
    print("written; it holds from the next conversation in Codex")


if __name__ == "__main__":
    main()
