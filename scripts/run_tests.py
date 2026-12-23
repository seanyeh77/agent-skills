#!/usr/bin/env python3
"""Runs test files at the same time, at most 6 at once (they wait almost half of their time), and a file with many tests in groups: nobody waits for one long file alone.

    run_tests.py TEST_FILE...

The tests of a file are read from its text (it is not run for that). A file where that could miss some (a test class with
another base than unittest.TestCase, load_tests) runs whole. Every group must report that it ran as many tests as it was
given. Every test uses a temporary folder of its own. Prints the output of what failed: a test that fails only beside the
others would pass when run again to see why. Exit code 1 when anything failed."""
import ast, concurrent.futures, itertools, os, re, subprocess, sys, time

WHOLE, SIZE = 20, 8          # a file with up to WHOLE tests is not split: starting Python again costs time too


def groups(path):
    """[(path, tests)]: the names for each run of the file, [] for all of them."""
    with open(path, encoding="utf-8") as f:
        tree = ast.parse(f.read())
    classes = [c for c in ast.walk(tree) if isinstance(c, ast.ClassDef)]
    names = ["%s.%s" % (c.name, d.name) for c in classes for d in c.body if isinstance(d, ast.FunctionDef) and d.name.startswith("test")]
    plain = all([ast.unparse(b) for b in c.bases] == ["unittest.TestCase"] for c in classes if any(n.startswith(c.name + ".") for n in names))
    odd = not plain or len(set(names)) < len(names) or any(isinstance(d, ast.FunctionDef) and d.name == "load_tests" for d in tree.body)
    if odd or len(names) <= WHOLE:
        return [(path, [])]
    n = -(-len(names) // SIZE)
    return [(path, names[i::n]) for i in range(n)]          # neighbours are often slow together: spread them


def run(group):
    """(what failed or "", tests that ran, seconds, path)"""
    path, names = group
    start = time.monotonic()
    r = subprocess.run([sys.executable, path, *names], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    ran = int((re.findall(r"(?m)^Ran (\d+) tests? in", r.stdout) or [0])[-1])
    bad = r.returncode or not ran or names and ran != len(names)
    said = "%s: exit code %d, %d%s tests ran\n%s" % (path, r.returncode, ran, " of %d" % len(names) if names else "", "\n".join(r.stdout.splitlines()[-40:]))
    return said if bad else "", ran, time.monotonic() - start, path


def main():
    files = sorted(sys.argv[1:], key=os.path.getsize, reverse=True)      # the largest first: a slow one that starts last is waited for alone
    turns = itertools.zip_longest(*map(groups, files))                    # so every file starts early, a slow group in it too
    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        done = list(pool.map(run, [g for turn in turns for g in turn if g]))
    bad = [d[0] for d in done if d[0]]
    print("\n".join(bad) or "%d tests in %d files; the longest run %d s (%s)" % (
        sum(d[1] for d in done), len(files), max(d[2] for d in done), os.path.basename(max(done, key=lambda d: d[2])[3])))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
