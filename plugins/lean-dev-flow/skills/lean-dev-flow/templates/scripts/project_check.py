#!/usr/bin/env python3
"""What slowly gets worse and nobody notices. Silent when there is nothing; otherwise at most five lines, each with the
command that fixes it. Deletes nothing. scripts/push.py runs it. Limits are in dev.json.

A line that keeps coming back: fix it, change the limit, or delete the check."""
import json, os, shlex, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def out(*a):
    try:
        r = subprocess.run(a, cwd=ROOT, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return r.stdout if r.returncode == 0 else ""


def worked_on(branch):
    """It had commits of its own: one that was only created also counts as merged for git, but someone may have just started."""
    return len(out("git", "reflog", "show", "--format=%h", "refs/heads/" + branch, "--").split()) > 1


def main():
    q = shlex.quote
    try:
        with open(os.path.join(ROOT, "dev.json")) as f:
            conf = json.load(f)
    except OSError:
        conf = {}
    say = []

    limit = conf.get("claude_md_max_lines", 100)
    try:
        with open(os.path.join(ROOT, "CLAUDE.md"), encoding="utf-8") as f:
            n = len(f.readlines())
        if n > limit:
            say.append("CLAUDE.md has %d lines (limit %d), read in every conversation: move details to docs/" % (n, limit))
    except OSError:
        say.append("no CLAUDE.md: every conversation searches for commands and places again")

    main_branch = out("git", "symbolic-ref", "--short", "refs/remotes/origin/HEAD").strip().replace("origin/", "", 1)
    main_branch = main_branch or next((b for b in ("main", "master") if out("git", "rev-parse", "-q", "--verify", "refs/heads/" + b)), "")
    merged = {b for b in out("git", "for-each-ref", "--merged", "refs/heads/" + main_branch, "--format=%(refname:short)", "refs/heads").split()
              if b != main_branch and worked_on(b)} if main_branch else set()
    in_tree = set()
    for block in out("git", "worktree", "list", "--porcelain").strip().split("\n\n")[1:]:
        path = block.split("\n")[0][len("worktree "):]
        branch = next((x[len("branch refs/heads/"):] for x in block.split("\n") if x.startswith("branch ")), "")
        in_tree.add(branch)
        if "\nprunable" in block:
            say.append("worktree %s is gone: git worktree prune" % path)
        elif branch in merged and not out("git", "-C", path, "status", "--porcelain").strip():
            # Removing it also deletes what git ignores, for example a local database or .env.
            if out("git", "-C", path, "status", "--porcelain", "--ignored").strip():
                say.append("worktree %s is merged, but holds ignored files; look at them first: git -C %s status --short --ignored" % (path, q(path)))
            else:
                say.append("worktree %s is merged: git worktree remove %s && git branch -d -- %s" % (path, q(path), q(branch)))
    here = out("git", "branch", "--show-current").strip()
    old = sorted(merged - in_tree - {here})
    if old:
        say.append("%d merged branch(es): git branch -d -- %s" % (len(old), " ".join(map(q, old[:6]))))

    if conf.get("image"):
        tags = out("docker", "images", conf["image"], "--format", "{{.Repository}}:{{.Tag}}").split()        # newest first
        extra, keep = [t for t in tags if not t.endswith(":<none>")], conf.get("images_to_keep", 2)
        if len(extra) > keep:
            say.append("%d images of %s (limit %d); check which ones run, then: docker rmi %s" % (len(extra), conf["image"], keep, " ".join(map(q, extra[keep:][:4]))))

    for line in say[:5]:
        print("CHECK " + line)
    if len(say) > 5:
        print("CHECK ... and %d more" % (len(say) - 5))
    return 0


if __name__ == "__main__":
    sys.exit(main())
