#!/usr/bin/env python3
"""Runs test files at the same time, at most 6 at once (they wait almost half of their time), and a file with many tests in groups: nobody waits for one long file alone.

    run_tests.py TEST_FILE...

unittest itself lists the tests of a file (run_tests.py --list TEST_FILE), as it does when the file runs by itself: an inherited,
an async or a generated test counts too. A file that cannot be listed runs whole. Every group must report that it ran as many tests as it was
given. Every test uses a temporary folder of its own. Prints the output of what failed: a test that fails only beside the
others would pass when run again to see why. Exit code 1 when anything failed."""
import concurrent.futures, importlib.util, itertools, os, re, subprocess, sys, time, unittest

WHOLE, SIZE = 20, 8          # a file with up to WHOLE tests is not split: starting Python again costs time too


def show(path):
    """Prints Class.test for every test of the file. A file that starts itself again (exec with its sys.argv) starts this again."""
    spec = importlib.util.spec_from_file_location("listed", path)
    sys.modules["listed"] = module = importlib.util.module_from_spec(spec)
    sys.path.insert(0, os.path.dirname(os.path.abspath(path)))
    spec.loader.exec_module(module)
    todo = [unittest.defaultTestLoader.loadTestsFromModule(module)]
    while todo:
        t = todo.pop()
        if isinstance(t, unittest.TestSuite):
            todo += t
        else:
            print("TEST %s.%s" % (type(t).__qualname__, t._testMethodName))


def groups(path):
    """[(path, tests)]: the names for each run of the file, [] for all of them (also when it cannot be listed: running it says why)."""
    r = subprocess.run([sys.executable, os.path.abspath(__file__), "--list", path], stdin=subprocess.DEVNULL, capture_output=True, text=True)
    names = [] if r.returncode else re.findall(r"(?m)^TEST (\S+)$", r.stdout)
    if len(names) <= WHOLE:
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
    if sys.argv[1] == "--list":
        return show(sys.argv[2])
    files = sorted(sys.argv[1:], key=os.path.getsize, reverse=True)      # the largest first: a slow one that starts last is waited for alone
    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        turns = itertools.zip_longest(*pool.map(groups, files))           # so every file starts early, a slow group in it too
        done = list(pool.map(run, [g for turn in turns for g in turn if g]))
    bad = [d[0] for d in done if d[0]]
    print("\n".join(bad) or "%d tests in %d files; the longest run %d s (%s)" % (
        sum(d[1] for d in done), len(files), max(d[2] for d in done), os.path.basename(max(done, key=lambda d: d[2])[3])))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
