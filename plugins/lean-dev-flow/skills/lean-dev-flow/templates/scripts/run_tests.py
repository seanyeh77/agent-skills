#!/usr/bin/env python3
"""Run all test suites listed in dev.json, several at a time, and print only a summary.

    scripts/run_tests.py                 everything
    scripts/run_tests.py --only NAME...  some suites (the limits for the total do not apply)
    scripts/run_tests.py --if-needed     nothing to do if exactly this commit has already passed
    scripts/run_tests.py --isolated      each suite with "reads" in a copy that has only those files: one that needs a file
                                         it does not name fails. Only what passed like this is not run again
    scripts/run_tests.py --force         also the suites that would not be run again; before a release

Fails when a suite fails, checks nothing, or when there are fewer checks in total than "min_checks". Says so when it
takes longer than "max_seconds". Change those limits on purpose, in a commit: slower or fewer is otherwise something
nobody notices. The output of each suite is in .git/dev-tests/NAME.log, that of a run in a copy in NAME.copy.log.

One run at a time in a worktree, and one run of everything at a time in the repository (memory). --only does not wait for a
run in another worktree: that is somebody in the middle of a change.

Each suite gets its own TEST_TMP (and TMPDIR) and TEST_PORT, so that suites do not get in each other's way: use them
instead of fixed paths and ports. Everything a suite started is stopped when it ends or when this is interrupted;
docker containers and programs started with setsid are not, so remove those in a trap.

A suite's command runs in "bash -e -o pipefail", so a failure in the middle counts. Put the slowest suite first in
dev.json. Counts come from pytest, vitest, jest, unittest, node --test and "go test -v"; for anything else give the suite
"checks": a regular expression whose one group is the number of checks that passed.

"reads" of a suite: the files and folders its answer depends on ("." is all). While their contents, all that dev.json says
about it, this script, the computer and what the commands in "tools" print (versions, installed packages, variables) are as
they were when it passed --isolated, it is not run again, for a day. The passes are in .git/dev-tests-passed, for all
worktrees; a new clone has none. Without "reads" it always runs, and so does one that reads a submodule or a linked folder.
A copy does not show everything that "reads" leaves out (git history, files a suite looks for or ignores), so once a day, and
after a change in dev.json, --isolated also runs the suite where it is: both have to pass, with the same number of checks.
"links": ignored folders a copy needs, such as web/node_modules; the copy shares them, so what a suite writes there stays.
A suite slower than "slow_suite" seconds (30) gets a line that says where its time goes and what to do. When this is stopped,
the suites that were running get their line too, with STOP, and the last line is the same: "...; slowest: NAME 12 s, NAME 3 s".
"""
import argparse, contextlib, fcntl, hashlib, json, os, pathlib, re, shutil, signal, socket, subprocess, sys, tempfile, threading, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUIDE = "; what to do: references/faster-checks.md and new-project.md (開始變慢或變亂時) of the lean-dev-flow skill"
# The last lines of the usual runners. Every summary in the output counts, and none may be empty.
SUMMARIES = (
    r"^(?:=+ )?((?:\d+ [a-z]+(?:, )?)+) in [\d.]+s.*$",                       # pytest
    r"^\s*Tests:?\s+(.*\d+ (?:passed|failed|skipped|todo).*)$",               # vitest, jest
    r"^Ran (\d+ tests? in .*(?:\n+(?:OK|FAILED|NO TESTS).*)?)",               # unittest
    r"^(?:#|ℹ) (pass \d+(?:\n(?:#|ℹ) fail \d+)?)$",                                                # node --test
)
SIGNALS = (signal.SIGHUP, signal.SIGINT, signal.SIGQUIT, signal.SIGTERM)
DAY = 24 * 3600                                            # some tests look at the clock
lock, running, stopping = threading.Lock(), {}, threading.Event()
sys.stdout.reconfigure(errors="replace")                   # a file name need not be UTF-8
for v in subprocess.run(["git", "rev-parse", "--local-env-vars"], capture_output=True, text=True).stdout.split():
    os.environ.pop(v, None)                                # GIT_DIR in a hook or "rebase -x": git in a copy would write to the real repository


def git(*a):
    r = subprocess.run(("git", "-C", ROOT) + a, capture_output=True, text=True, errors="surrogateescape")
    return r.stdout.strip() if r.returncode == 0 else ""


def summaries(text, own=None):
    """(checks that passed, failures) of each summary in the output."""
    text = re.sub(r"\x1b\[[0-9;]*m", "", text)
    if own:
        return [(int(n), 0) for n in re.findall(own, text, re.M)]
    num = lambda p, s: int((re.findall(p, s) or [0])[0])
    found = []
    for p in SUMMARIES:
        for s in re.findall(p, text, re.M):
            ran = num(r"^(\d+) tests? in", s)
            bad = num(r"(\d+) failed", s) + num(r"(\d+) errors?\b", s) + num(r"fail (\d+)", s) + num(r"failures=(\d+)", s) + num(r"errors=(\d+)", s)
            good = ran - bad - num(r"skipped=(\d+)", s) if ran else num(r"(\d+) passed", s) or num(r"^pass (\d+)", s)
            found.append((good, bad))
    go = len(re.findall(r"^\s*--- PASS", text, re.M))                         # go test -v (without -v there is no count)
    return found + [(go, len(re.findall(r"^\s*--- FAIL", text, re.M)))] * bool(go)


def reads(name, wanted):
    return any(w == "." or (name + "/").startswith(w + "/") for w in map(os.path.normpath, wanted))


def content(p):
    link = "link %s " % os.readlink(p) if os.path.islink(p) else ""
    if os.path.isfile(p) and os.access(p, os.R_OK):
        return link + "%o %s" % (os.stat(p).st_mode & 0o111, hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest())
    return link + (os.urandom(8).hex() if os.path.exists(p) else "")   # what git does not list (a submodule, a linked folder) never counts as unchanged


def contents():
    """{path: hash} of every file that is tracked, or new and not ignored."""
    names = filter(None, git("-c", "core.quotePath=false", "ls-files", "-z", "-co", "--exclude-standard").split("\0"))
    return {n.rstrip("/"): content(os.path.join(ROOT, n)) for n in names if os.path.lexists(os.path.join(ROOT, n))}


def lead_back(links):
    """Where links in the folders "links" lead to in this repository (npm and pnpm workspaces): a copy reads the real files there."""
    top, found = os.path.realpath(ROOT), set()
    for d, dirs, names in (x for n in links for x in os.walk(os.path.join(ROOT, n))):
        for p in (os.path.join(d, x) for x in dirs + names):
            if os.path.islink(p) and os.path.exists(p):
                to = os.path.relpath(os.path.realpath(p), top)
                if to.split("/")[0] != ".." and not reads(to, links):
                    found.add(to)
    return sorted(found)


def declared(suite, conf):
    """The start of the names of its records: the suite, and a hash of all that dev.json says about what it depends on."""
    return suite["name"] + "-" + hashlib.sha256(json.dumps([suite, conf["tools"], conf.get("links")], sort_keys=True).encode()).hexdigest()


def key(suite, conf, files, tools):
    h = hashlib.sha256(json.dumps([os.uname(), tools]).encode() + pathlib.Path(__file__).read_bytes())
    for n in sorted(files):
        if reads(n, suite["reads"]):
            h.update(("%s\0%s\0" % (n, files[n])).encode(errors="surrogateescape"))
    return declared(suite, conf) + h.hexdigest()


def copy(suite, files, links, back, to):
    """Makes the copy. True: a file is not as it was when this began."""
    missing, moved = [n for n in back if not reads(n, suite["reads"])], False
    if missing:
        raise OSError('a link in a folder of "links" (dev.json) leads to %s, so a copy would read it unseen: add it to "reads"' % ", ".join(missing))
    for n in files:
        if reads(n, suite["reads"]):
            os.makedirs(os.path.dirname(os.path.join(to, n)), exist_ok=True)
            p, q = os.path.join(ROOT, n), os.path.join(to, n)
            if os.path.islink(p):                          # one that names the real tree in full would lead out of the copy
                old = os.readlink(p)
                os.symlink(to + old[len(ROOT):] if old.startswith(ROOT + "/") else old, q)
            else:
                shutil.copytree(p, q, symlinks=True) if os.path.isdir(p) else shutil.copy2(p, q)
                moved |= content(q) != files[n]
    for n in links:
        if os.path.isdir(os.path.join(ROOT, n)):
            os.makedirs(os.path.dirname(os.path.join(to, n)), exist_ok=True)
            os.symlink(os.path.join(ROOT, n), os.path.join(to, n))
    subprocess.run("git init -q && git add -A && git -c user.name=x -c user.email=x@x -c commit.gpgsign=false -c core.hooksPath=/dev/null commit -q --allow-empty -m x", shell=True, cwd=to, check=True, start_new_session=True)   # a TERM for all of us must not look like a copy that failed
    return moved


def advice(suite, sec, cpu):
    """Where the time of a slow suite goes and what to do, for someone who read no guide."""
    if cpu < 0.6 * sec:
        say = "it mostly waits, or the computer was busy (--only %s --force tells which). Look for fixed sleeps, time-outs that run out, slow starts and stops. " \
              "Wait for the event, not for a time: look every 0.05 s, with a limit" % suite["name"]
    elif cpu < 1.3 * sec and (os.cpu_count() or 1) > 1:
        say = "it uses one core. Run its files at the same time (count the processes: \"auto\" can mean 1), split a long test, start the slowest first"
    else:
        say = "it computes. Profile it, and do repeated work once: reading the same file, hashing, starting programs"
    return say + ("" if "reads" in suite else '. It has no "reads" in dev.json, so it runs after every change')


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def stop(group):
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(group, sig)
        except (ProcessLookupError, PermissionError):
            return
        for _ in range(20):
            time.sleep(0.05)
            try:
                os.killpg(group, 0)
            except (ProcessLookupError, PermissionError):
                return


def remove(tmp):
    for d, _, _ in os.walk(tmp):                           # tests may leave read-only directories
        os.chmod(d, 0o700)
    shutil.rmtree(tmp, ignore_errors=True)


def run(suite, *how):
    tmp = tempfile.mkdtemp(prefix="test-%s-" % suite["name"])
    try:
        return run_in(tmp, suite, *how)
    except (OSError, shutil.Error, subprocess.CalledProcessError) as e:
        return {"name": suite["name"], "sec": 0, "cpu": 0, "n": 0, "why": "could not be started: %s" % e, "text": "", "log": "nothing", "moved": True}
    finally:
        remove(tmp)


def run_in(tmp, suite, limit, logs, only=None):
    path, where, t0, why, cpu, moved = os.path.join(logs, suite["name"] + (".copy.log" if only else ".log")), ROOT, time.monotonic(), "", 0, False
    if only:
        where = os.path.join(tmp, "copy")
        os.mkdir(where)
        moved = copy(suite, *only, where)
    with open(path, "wb") as out:
        with lock:
            if stopping.is_set():
                return {"name": suite["name"], "sec": time.monotonic() - t0, "cpu": 0, "n": 0, "why": "not started yet", "text": "", "log": path, "moved": moved}
            p = subprocess.Popen(["bash", "-e", "-o", "pipefail", "-c", suite["run"]], cwd=where, stdin=subprocess.DEVNULL, stdout=out, stderr=out, start_new_session=True,
                                 env={**os.environ, "TEST_TMP": tmp, "TMPDIR": tmp, "TEST_PORT": str(free_port())})
            running[p.pid] = p
        while p.returncode is None and not why:
            pid, status, used = os.wait4(p.pid, os.WNOHANG)        # not p.wait(): this also tells the CPU time
            if pid:
                p.returncode, cpu = os.waitstatus_to_exitcode(status), used.ru_utime + used.ru_stime
                why = "exit code %d" % p.returncode if p.returncode else ""
            elif time.monotonic() - t0 > limit:
                why = "still running after %d s" % limit
            else:
                time.sleep(0.02)
        stop(p.pid)                                        # also a server the suite left behind
        p.wait()
    with lock:
        running.pop(p.pid, None)
    text = pathlib.Path(path).read_text(errors="replace")
    sums = summaries(text, suite.get("checks"))
    if not why and any(bad for _, bad in sums):
        why = "reports failures, but ended as if all was well"
    if not why and (not sums or min(n for n, _ in sums) < 1):
        why = "checked nothing" + (" in one of its %d parts" % len(sums) if len(sums) > 1 else "" if sums else ' that can be counted: if it did, give it "checks" in dev.json (see the top of this file)')
    return {"name": suite["name"], "sec": time.monotonic() - t0, "cpu": cpu, "n": sum(n for n, _ in sums), "why": why, "text": text, "log": path, "moved": moved}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", nargs="+", metavar="NAME")
    ap.add_argument("--if-needed", action="store_true")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--isolated", action="store_true")
    a = ap.parse_args()
    conf = json.loads(pathlib.Path(ROOT, "dev.json").read_text())
    names = [s["name"] for s in conf["tests"]]
    if len(set(names)) != len(names) or not all(re.fullmatch(r"[\w-]+", n) for n in names):
        sys.exit("dev.json: every suite needs its own name, of letters, digits, - and _")
    suites = [s for s in conf["tests"] if not a.only or s["name"] in a.only]
    if any("reads" in s for s in suites) and "tools" not in conf:
        sys.exit('dev.json: a suite with "reads" also depends on what is installed: add "tools", commands that print it, '
                 'such as ["python3 -m pip freeze", "node --version", "echo $MY_SETTING"]')
    if not suites or (a.only and len(suites) != len(set(a.only))):
        sys.exit("no such suite; dev.json has: " + ", ".join(s["name"] for s in conf["tests"]))

    home = git("rev-parse", "--absolute-git-dir")
    if not home:
        sys.exit("not a git repository: git init first")
    logs, ok_file = (os.path.join(home, x) for x in ("dev-tests", "dev-tests-ok"))
    os.makedirs(logs, exist_ok=True)
    state = lambda: "" if git("status", "--porcelain", "--untracked-files=normal") else git("rev-parse", "HEAD^{tree}")
    before = state()
    if a.if_needed and not a.force and before and os.path.exists(ok_file) and open(ok_file).read() == before:
        print("tests already passed for this commit")
        return 0
    shared = os.path.join(ROOT, git("rev-parse", "--git-common-dir"))
    # Everything twice at once would need twice the memory; two runs in one worktree would write the same logs. In this order:
    # while this waits for the first, --only here can still run.
    guards = [open(p, "w") for p in [os.path.join(shared, "dev-tests.lock")] * (not a.only) + [os.path.join(home, "dev-tests-here.lock")]]
    for guard in guards:
        try:
            fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            print("waiting for another test run to finish", flush=True)
            fcntl.flock(guard, fcntl.LOCK_EX)

    files, kept, keys = contents(), os.path.join(shared, "dev-tests-passed"), {}
    for s in suites:
        if "reads" in s and (not s["reads"] or not isinstance(s["reads"], list) or [w for w in s["reads"] if not w or not any(reads(n, [w]) for n in files)]):
            sys.exit('dev.json: "reads" of %s must be a list, each entry a file or folder that git does not ignore (a submodule or a linked folder: itself, not what is in it): %s' % (s["name"], s["reads"]))
    if any("reads" in s for s in suites):
        tools = [subprocess.run(["bash", "-o", "pipefail", "-ec", c], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace") for c in conf["tools"]]
        for t in (t for t in tools if t.returncode):
            print("  every suite runs: a command in \"tools\" (dev.json) failed: %s: %s" % (t.args[-1], t.stdout.strip()[-200:]))
        tools = [t.stdout + (os.urandom(8).hex() if t.returncode else "") for t in tools]
        keys = {s["name"]: key(s, conf, files, tools) for s in suites if "reads" in s}
    os.makedirs(kept, exist_ok=True)
    for f in os.listdir(kept):
        with contextlib.suppress(FileNotFoundError):               # another run was faster
            if time.time() - os.stat(os.path.join(kept, f)).st_mtime > DAY:
                os.remove(os.path.join(kept, f))
    # A record is the pass of a copy, named by key(). Next to it: declared() + ".place", it passed where it is and in a copy, with as
    # many checks; key() + ".differ", it did not with as many, so with these files it fails.
    passed, known = {}, {s["name"] for s in suites if s["name"] in keys and os.path.exists(os.path.join(kept, declared(s, conf) + ".place"))}
    for n, k in keys.items():
        with contextlib.suppress(OSError, ValueError):             # none, or cut short
            passed[n] = int(pathlib.Path(kept, k).read_text())
    same = {} if a.force else {n: passed[n] for n in keys if n in passed and n in known}
    if not a.force:
        for why, which in (
                ("not run, same files as when they passed --isolated (--force runs them)", same),
                ('run every time, no "reads" in dev.json', [s["name"] for s in suites if "reads" not in s]),
                ("run, their files or tools changed since they passed --isolated", [n for n in keys if n in known and n not in same]),
                ("run, as they are now in dev.json they have not passed --isolated both here and in a copy within a day", [n for n in keys if n not in known])):
            if which:
                print("  %s: %s" % (why, ", ".join(which)))
    if not a.only and os.path.exists(ok_file):
        os.remove(ok_file)                                         # from here on only a new pass counts
    todo = []                                                      # (suite, in a copy?)
    for s in (s for s in suites if s["name"] not in same):
        n = s["name"]
        todo += [(s, True)] * (a.isolated and n in keys and (a.force or n not in passed)) + [(s, False)] * (not a.isolated or n not in known)
    done, planned, t0 = {}, [(s["name"], copied) for s, copied in todo], time.monotonic()
    only = (files, conf.get("links", []), lead_back(conf.get("links", [])) if a.isolated else [])

    def worker():
        while not stopping.is_set():
            with lock:
                if not todo:
                    return
                s, copied = todo.pop(0)
            n = s["name"]
            r = run(s, s.get("timeout", conf.get("suite_timeout", 600)), logs, only if copied else None)
            with lock:
                cut, r["hint"], twin = stopping.is_set() and r["why"], copied and r["why"] and not stopping.is_set(), done.get((n, not copied))
                if n in keys and not r["why"]:
                    differ, other = os.path.join(kept, keys[n] + ".differ"), twin["n"] if twin and not twin["why"] else r["n"] if copied else passed.get(n, r["n"])
                    if other != r["n"] or os.path.exists(differ):
                        pathlib.Path(differ).touch()
                        r["why"] = 'not as many checks here (%d) as in a copy with only its "reads" (%d): it skips or does not find what they leave out; ' \
                                   "fails until its files or dev.json change" % ((other, r["n"]) if copied else (r["n"], other))
                done[n, copied] = r
                if r["why"] and not cut:                           # passed before, and now it does not: at once, a Ctrl-C may follow
                    for f in [ok_file] + [os.path.join(kept, k) for k in os.listdir(kept) if k.rpartition("-")[0] == n and not k.endswith(".differ")]:
                        pathlib.Path(f).unlink(missing_ok=True)
                print("  %-16s %s %4d checks %6.1f s, CPU %5.1f s%s" % (n, "STOP" if cut else "FAIL" if r["why"] else "ok  ", r["n"], r["sec"], r["cpu"],
                                                                       "".join("  " + x for x in ("in a copy" * copied, r["why"]) if x)), flush=True)
                if r["sec"] > s.get("slow_suite", conf.get("slow_suite", 30)):
                    print("    slow: " + advice(s, r["sec"], r["cpu"]), flush=True)

    def interrupted(sig, _frame):
        for x in SIGNALS:                                          # a second Ctrl-C must not stop the cleaning up
            signal.signal(x, signal.SIG_IGN)
        raise SystemExit(128 + sig)
    for sig in SIGNALS:
        signal.signal(sig, interrupted)
    threads = [threading.Thread(target=worker) for _ in range(max(1, conf.get("jobs", 1)))]
    try:
        for t in threads:
            t.start()
        while any(t.is_alive() for t in threads):
            time.sleep(0.05)
    finally:
        stopping.set()
        with lock:
            groups = list(running)
        for g in groups:
            stop(g)
        for t in threads:
            t.join()
        sec, total = time.monotonic() - t0, sum({**same, **{n: r["n"] for (n, _), r in done.items()}}.values())
        bad = list(dict.fromkeys([n for (n, _), r in done.items() if r["why"]] + sorted(n for n, copied in planned if (n, copied) not in done)))
        for (n, _), r in done.items():
            if r["why"]:
                print("\n--- %s: the end of %s" % (n, r["log"]), *r["text"].splitlines()[-25:], sep="\n")
        if any(r["hint"] for r in done.values()):
            print('In a copy with only the files in its "reads" (dev.json): if a file is missing above, add it there')
        slowest = ", ".join("%s %.0f s" % (n, r["sec"]) for (n, _), r in sorted(done.items(), key=lambda x: -x[1]["sec"])[:3])
        print("%s: %d checks in %.0f s%s%s" % ("stopped" if sys.exc_info()[0] else "FAILED" if bad else "passed", total, sec,
                                               ", problems in " + ", ".join(bad) if bad else "", "; slowest: " + slowest if slowest else ""), flush=True)
    now = contents()                                               # what changed under a suite while it ran does not count
    for s in (s for s in suites if s["name"] in keys and s["name"] not in bad):
        n, copied, here = s["name"], done.get((s["name"], True)), done.get((s["name"], False))
        if key(s, conf, now, tools) == keys[n] and not (copied and copied["moved"]):
            if copied:
                pathlib.Path(kept, keys[n]).write_text(str(copied["n"]))
            if here and (copied or n in passed):
                pathlib.Path(kept, declared(s, conf) + ".place").touch()
    if not a.only:
        if not bad and total < conf.get("min_checks", 1):
            print("FAILED: at least %d checks expected (min_checks in dev.json)%s" % (conf["min_checks"], GUIDE))
            bad = ["min_checks"]
        if sec > conf.get("max_seconds", 1e9):
            print("slower than the limit of %d s (max_seconds in dev.json)%s" % (conf["max_seconds"], GUIDE))
    if not bad and not a.only and before and before == state():      # not if something changed meanwhile
        pathlib.Path(ok_file).write_text(before)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
