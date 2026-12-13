#!/usr/bin/env python3
"""Push the current branch: only committed work, only after the tests passed for exactly this commit, and no secrets.

Looks at everything the remote does not have yet, also what a later commit removed again. A secret that is found is
never printed. For a false alarm in a line of code, put "secret-scan: allow" on that line."""
import os, re, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SECRET = re.compile(rb"""-----BEGIN[ ][A-Z ]*PRIVATE[ ]KEY-----
    | (?<![A-Za-z0-9_-]) (?: (?:AKIA|ASIA)[0-9A-Z]{16} | gh[pousr]_[A-Za-z0-9]{36} | github_pat_[A-Za-z0-9_]{60}
      | glpat-[A-Za-z0-9_-]{20} | xox[abprs]-[A-Za-z0-9-]{20} | sk-[A-Za-z0-9_-]{32} | [rs]k_live_[A-Za-z0-9]{20}
      | AIza[0-9A-Za-z_-]{35} | hf_[A-Za-z0-9]{30} | npm_[A-Za-z0-9]{36} )""", re.X)
SECRET_FILE = re.compile(r"(^|/)(\.envrc|\.env(\..+)?|[^/]+\.env|id_(rsa|ecdsa|ed25519)|credentials\.json|[^/]+\.(p12|pfx))$")
EXAMPLE = re.compile(r"\.(example|sample|template)$")


def git(*a):
    r = subprocess.run(("git", "-C", ROOT) + a, capture_output=True)
    if r.returncode:
        sys.exit("git %s: %s" % (a[0], r.stderr.decode(errors="replace").strip()))
    return r.stdout


def look(commit):
    """What in this commit must not be published. For a merge: what neither side had (-c); the sides are looked at
    as commits of their own."""
    if SECRET.search(git("log", "-1", "--format=%B", commit)):
        yield "the commit message"
    for name in git("diff-tree", "-r", "-c", "--root", "--no-commit-id", "--no-renames", "--diff-filter=d", "--name-only", "-z", commit).split(b"\0"):
        name = name.decode(errors="replace")
        if SECRET_FILE.search(name) and not EXAMPLE.search(name):
            yield name + " (a file that usually holds secrets)"
    path = "?"
    for line in git("diff-tree", "-p", "-r", "-c", "--root", "--no-commit-id", "--no-renames", "--no-ext-diff", "--no-textconv", "--text", commit).split(b"\n"):
        if line.startswith(b"+++ "):
            path = line[4:].decode(errors="replace")
        if b"+" in line[:8] and SECRET.search(line) and b"secret-scan: allow" not in line:
            yield "a line in " + path


def state():
    return git("rev-parse", "HEAD").decode().strip(), git("rev-parse", "--abbrev-ref", "HEAD").decode().strip(), \
        git("status", "--porcelain", "--untracked-files=normal")


def main():
    commit, branch, dirty = start = state()
    if dirty:
        sys.exit("uncommitted changes: commit them first")
    if branch == "HEAD":
        sys.exit("not on a branch")
    found = ["%s: %s" % (c[:10], what) for c in git("rev-list", commit, "--not", "--remotes=origin").decode().split() for what in look(c)]
    if found:
        sys.exit("looks like a secret, not pushed:\n  " + "\n  ".join(found[:10])
                 + "\nRemoving it in a new commit is not enough: rewrite these commits, and replace the secret if it was ever published.")
    here = os.path.join(ROOT, "scripts")
    if subprocess.run([sys.executable, os.path.join(here, "run_tests.py"), "--if-needed"]).returncode:
        sys.exit("tests failed, not pushed")
    subprocess.run([sys.executable, os.path.join(here, "project_check.py")])
    if state() != start:
        sys.exit("something changed while the tests ran, not pushed: run this again")
    return subprocess.run(["git", "-C", ROOT, "push", "origin", "%s:refs/heads/%s" % (commit, branch)]).returncode


if __name__ == "__main__":
    sys.exit(main())
