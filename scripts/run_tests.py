#!/usr/bin/env python3
"""Runs test files at the same time and a file with many tests in groups: nobody waits for one long file alone. At most 6 at once, and beside them 6 of files that mostly wait.

    run_tests.py [--all] TEST_FILE...

A file that passed within a day is not run again while nothing it can read changed: for a test in plugins/NAME the files of that
plugin, for any other the whole repository, new files included; for both, Python and this script. So a test of a plugin reads nothing
of the repository outside that plugin. Lines at the start of a test file say more:
    # reads: PATH...   only these files and folders count, from the folder of the plugin (or of the repository). The file runs in a
                       copy with nothing else in it, outside git, so a path that is missing here fails instead of hiding a change
    # waits            it needs little processor time
--all runs every file. What passed is kept in the git folder (tests-passed.json).

unittest itself lists the tests of a file (run_tests.py --list TEST_FILE), as it does when the file runs by itself: an inherited,
an async or a generated test counts too. When anything about the list is not sure, the file runs whole. Every group must report that it ran as many tests as it was
given. Every test uses a temporary folder of its own. Prints the output of what failed: a test that fails only beside the
others would pass when run again to see why. Exit code 1 when anything failed."""
import concurrent.futures, hashlib, importlib.util, itertools, json, os, re, shutil, subprocess, sys, tempfile, time, unittest

DAY = 24 * 3600
WHOLE, SIZE = 20, 8          # a file with up to WHOLE tests is not split: starting Python again costs time too


def show(path):
    """Prints the tests of the file as Class.test, or none when a name might not lead back to exactly that test.
    A file that starts itself again (exec with its sys.argv) starts this again."""
    spec = importlib.util.spec_from_file_location("listed", path)
    sys.modules["listed"] = module = importlib.util.module_from_spec(spec)
    sys.path.insert(0, os.path.dirname(os.path.abspath(path)))
    spec.loader.exec_module(module)
    todo, tests = [unittest.defaultTestLoader.loadTestsFromModule(module)], []
    while todo:
        t = todo.pop()
        if isinstance(t, unittest.TestSuite):
            todo += t
        else:
            tests.append(t)
    names = ["%s.%s" % (type(t).__name__, getattr(t, "_testMethodName", "?")) for t in tests]
    sure = (not hasattr(module, "load_tests") and len(set(names)) == len(names) and all(re.fullmatch(r"\w+\.\w+", n) for n in names)
            and all(getattr(module, type(t).__name__, None) is type(t) for t in tests))
    print("\nTESTS " + json.dumps(names if sure else []))


def git(folder, *args):
    r = subprocess.run(["git", "-C", folder, *args], stdin=subprocess.DEVNULL, capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


def marks(path):
    """([paths after "# reads:"] or None, has "# waits"), from the first 10 lines"""
    with open(path, encoding="utf-8", errors="replace") as f:
        head = "".join(itertools.islice(f, 10))
    reads = re.findall(r"(?m)^# reads: *(.*)$", head)
    return " ".join(reads).split() if reads else None, bool(re.search(r"(?m)^# waits$", head))


def inputs(path):
    """(root of the repository, name of the file in it, every file its tests can read), or None when that is not known"""
    folder = os.path.dirname(os.path.abspath(path))
    root = (git(folder, "rev-parse", "--show-toplevel") or "").rstrip("\n")
    if not root:
        return None
    name = os.path.relpath(os.path.realpath(path), os.path.realpath(root))
    plugin = re.match(r"plugins/[^/]+/", name)
    top = plugin[0] if plugin else "."
    files = git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", top)
    if not files or name not in files.split("\0"):
        return None
    files = sorted(f for f in set(files.split("\0")) - {""} if os.path.isfile(os.path.join(root, f)) or os.path.islink(os.path.join(root, f)))      # listed too: a deleted one, the folder of another repository
    reads = marks(path)[0]
    if reads is not None:
        reads = [os.path.normpath(os.path.join(top, r)) for r in reads]
        for r in reads:
            if not any(f == r or f.startswith(r + "/") for f in files):
                sys.exit("%s: nothing at %s, named in its \"# reads:\"" % (path, r))
        files = [f for f in files if f == name or any(f == r or f.startswith(r + "/") for r in reads)]
    return root, name, files


def copy(path, folder):
    """Where to run the file: in a copy with what its "# reads:" names, without that line where it is"""
    if marks(path)[0] is None:
        return path
    known = inputs(path)
    if not known:
        return path
    root, name, files = known
    for f in files:
        to = os.path.join(folder, f)
        os.makedirs(os.path.dirname(to), exist_ok=True)
        shutil.copy2(os.path.join(root, f), to, follow_symlinks=False)
    return os.path.join(folder, name)


def state(path):
    """A hash of everything the tests of this file can read, or None when that is not known: then the file runs."""
    known = inputs(path)
    if not known:
        return None
    root, name, files = known
    h = hashlib.sha256()
    def add(*parts):
        for part in parts:
            part = part if isinstance(part, bytes) else str(part).encode("utf-8", "surrogateescape")
            h.update(b"%d:" % len(part) + part)
    try:
        with open(__file__, "rb") as f:
            add(name, sys.executable, sys.version, f.read())
        with open(path, "rb") as f:
            if b"origin/main" in f.read():      # it compares with what is published
                add(git(root, "rev-parse", "origin/main:" + "/".join(name.split("/")[:2] if name.startswith("plugins/") else [])) or "")
        for each in files:
            full = os.path.join(root, each)
            add(each, os.lstat(full).st_mode & 0o100, os.readlink(full) if os.path.islink(full) else "")
            if os.path.isfile(full):
                with open(full, "rb") as f:
                    add(f.read())
    except (OSError, UnicodeError):
        return None
    return h.hexdigest()


def passed(folder, new=()):
    """{state: when it passed} of the last day; with NEW: these passed now."""
    where = git(folder, "rev-parse", "--path-format=absolute", "--git-common-dir")
    if not where:
        return {}
    path, now = os.path.join(where.rstrip("\n"), "tests-passed.json"), time.time()
    try:
        with open(path, encoding="utf-8") as f:
            kept = {k: t for k, t in json.load(f).items() if 0 <= now - t < DAY}
    except (OSError, ValueError, AttributeError, TypeError):
        kept = {}
    if new:
        kept.update(dict.fromkeys(new, now))
        with open("%s.%d" % (path, os.getpid()), "w", encoding="utf-8") as f:
            json.dump(kept, f)
        os.replace(f.name, path)
    return kept


def groups(path):
    """[(path, tests)]: the names for each run of the file, [] for all of them: a short file, or one whose list is not sure."""
    with open(path, encoding="utf-8") as f:
        text = f.read()
    # nothing else that only a run of the file does
    plain = text.count("\nif __name__") == 1 and re.search(r"\nif __name__ == ['\"]__main__['\"]:\s+unittest\.main\(\)\s*$", text)
    r = plain and subprocess.run([sys.executable, os.path.abspath(__file__), "--list", path], stdin=subprocess.DEVNULL, capture_output=True, text=True)
    found = re.findall(r"(?m)^TESTS (\[.*\])$", r.stdout) if r and r.returncode == 0 else []
    names = json.loads(found[0]) if len(found) == 1 else []
    if len(names) <= WHOLE:
        return [(path, [])]
    n = -(-len(names) // SIZE)
    return [(path, names[i::n]) for i in range(n)]          # neighbours are often slow together: spread them


def run(group, path):
    """(what failed or "", tests that ran, seconds, path); GROUP names the file to run, PATH the one it is a copy of"""
    at, names = group
    start = time.monotonic()
    r = subprocess.run([sys.executable, at, *names], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    ran = int((re.findall(r"(?m)^Ran (\d+) tests? in", r.stdout) or [0])[-1])
    bad = r.returncode or not ran or names and ran != len(names)
    said = "%s: exit code %d, %d%s tests ran\n%s" % (path, r.returncode, ran, " of %d" % len(names) if names else "", "\n".join(r.stdout.splitlines()[-40:]))
    return said if bad else "", ran, time.monotonic() - start, path


def main():
    if sys.argv[1] == "--list":
        return show(sys.argv[2])
    every = "--all" in sys.argv[1:]
    files = [f for f in sys.argv[1:] if f != "--all"]
    before = {f: state(f) for f in files}
    known = {} if every else passed(os.path.dirname(os.path.abspath(files[0])))
    same = [f for f in files if before[f] in known]
    files = sorted(set(files) - set(same), key=os.path.getsize, reverse=True)      # the largest first: a slow one that starts last is waited for alone
    with tempfile.TemporaryDirectory() as d, concurrent.futures.ThreadPoolExecutor(6) as busy, concurrent.futures.ThreadPoolExecutor(6) as waits:
        at = {f: copy(f, os.path.join(d, str(i))) for i, f in enumerate(files)}
        turns = itertools.zip_longest(*busy.map(lambda f: [(g, f) for g in groups(at[f])], files))       # so every file starts early, a slow group in it too
        done = [r.result() for r in [(waits if marks(f)[1] else busy).submit(run, g, f) for turn in turns for g, f in filter(None, turn)]]
    bad = [d[0] for d in done if d[0]]
    failed = {d[3] for d in done if d[0]}
    new = [before[f] for f in files if f not in failed and before[f] and state(f) == before[f]]     # not when it was edited meanwhile
    if new:
        passed(os.path.dirname(os.path.abspath(files[0])), new)
    unchanged = "%d files passed within a day and nothing they read changed: not run again (--all runs them)" % len(same)
    if not done:
        print(unchanged)
        return 0
    print("\n".join(bad) or "%d tests in %d files; the longest run %d s (%s)%s" % (
        sum(d[1] for d in done), len(files), max(d[2] for d in done), os.path.basename(max(done, key=lambda d: d[2])[3]), "; " + unchanged if same else ""))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
