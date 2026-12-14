#!/usr/bin/env python3
"""Plants one mistake at a time and shows which ones the tests miss.

    scripts/mutate.py LIST.json [--setup CMD] [--dir COPY] [--timeout 120]

LIST.json: [{"file": "src/money.ts", "old": "a < b", "new": "a <= b", "test": "npm test -- money"}, ...]
"old" must occur exactly once in the file. "test" runs in a shell at the top of the copy; run only the tests that matter.
Works in a temporary git worktree of HEAD (commit first), never in your checkout. --setup installs dependencies there.
--dir uses an existing copy (another worktree) instead; it must have no uncommitted changes.
Exit code: 0 all caught, 1 some missed, 2 the list or the unchanged tests are wrong, so the result says nothing.
"""
import argparse, collections, json, os, shutil, signal, subprocess, sys, tempfile


# A change of the same length within one second looks unchanged to Python, which would then run the old .pyc.
ENV = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}


def git(top, *args):
    return subprocess.run(["git", "-C", top, *args], check=True, capture_output=True, text=True).stdout.strip()


def run(cmd, top, timeout):
    """(exit code or None after the timeout, output). Ends everything the command started."""
    with tempfile.TemporaryFile("w+", errors="replace") as out:
        p = subprocess.Popen(cmd, shell=True, cwd=top, env=ENV, stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            code = p.wait(timeout)
        except subprocess.TimeoutExpired:
            code = None
        finally:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            p.wait()
        out.seek(0)
        return code, out.read()


def broken(message, output=""):
    print(message + "".join("\n    " + line for line in output.splitlines()[-15:]))
    return 2


def check(items, top, timeout):
    for cmd in dict.fromkeys(i["test"] for i in items):
        code, output = run(cmd, top, timeout)
        if code != 0:
            return broken("the tests fail without any mistake (%s): %s" % ("timeout" if code is None else "exit %d" % code, cmd), output)
    tally, wrong = collections.defaultdict(list), 0
    for i in items:
        path = os.path.join(top, i["file"])
        try:
            with open(path, encoding="utf-8", newline="") as f:
                before = f.read()
            n = before.count(i["old"])
        except OSError:
            n = -1
        if n != 1 or i["old"] == i["new"]:
            why = "no such file" if n < 0 else "old and new are the same" if n == 1 else '"old" occurs %d times, not once' % n
            result, wrong = "LIST ERROR, %s" % why, wrong + 1
        else:
            try:
                with open(path, "w", encoding="utf-8", newline="") as f:
                    f.write(before.replace(i["old"], i["new"]))
                code, _ = run(i["test"], top, timeout)
            finally:
                with open(path, "w", encoding="utf-8", newline="") as f:
                    f.write(before)
            result = "caught (timeout)" if code is None else "caught" if code else "MISSED"
            tally[i["file"]].append(code != 0)
        print("%-17s %s: %s -> %s" % (result, i["file"], " ".join(i["old"].split())[:60], " ".join(i["new"].split())[:60]), flush=True)
    for file, caught in tally.items():
        print("%s: %d of %d caught" % (file, sum(caught), len(caught)))
    if wrong:
        return broken("%d entries of the list are wrong: correct them and run again" % wrong)
    return 0 if all(all(c) for c in tally.values()) else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("list")
    ap.add_argument("--setup")
    ap.add_argument("--dir")
    ap.add_argument("--timeout", type=float, default=120)
    a = ap.parse_args()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))   # so that finally runs
    try:
        with open(a.list, encoding="utf-8") as f:
            items = json.load(f)
        ok = isinstance(items, list) and items and all(isinstance(i.get(k), str) for i in items for k in ("file", "old", "new", "test"))
    except (OSError, ValueError, AttributeError) as e:
        return broken("%s: %s" % (a.list, e))
    if not ok or any(not i["old"] for i in items):
        return broken('%s: a list of entries with "file", "old", "new" and "test" is needed' % a.list)
    here = git(".", "rev-parse", "--show-toplevel")
    if a.dir:
        top = git(a.dir, "rev-parse", "--show-toplevel")
        if os.path.realpath(top) == os.path.realpath(here):
            return broken("--dir is this checkout: give a copy of it")
        if git(top, "status", "--porcelain"):
            return broken("--dir has uncommitted changes")
        return check(items, top, a.timeout)
    for file in dict.fromkeys(i["file"] for i in items):
        if git(here, "status", "--porcelain", "--", file):
            return broken("%s has changes that are not committed: the copy would not have them" % file)
    tmp = tempfile.mkdtemp(prefix="mutate-")
    top = os.path.join(tmp, "tree")
    try:
        git(here, "worktree", "add", "-q", "--detach", top, "HEAD")
        if a.setup:
            code, output = run(a.setup, top, 900)
            if code != 0:
                return broken("--setup failed", output)
        return check(items, top, a.timeout)
    finally:
        subprocess.run(["git", "-C", here, "worktree", "remove", "--force", top], capture_output=True)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
