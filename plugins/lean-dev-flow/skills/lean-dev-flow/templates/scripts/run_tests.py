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
docker containers and programs started with setsid are not, so remove those in a trap: a suite that is stopped gets one TERM
and "stop_seconds" (100, which is also the most: lane.sh gives this script 120) to do so, then KILL.

A suite's command runs in "bash -e -o pipefail", so a failure in the middle counts. Put the slowest suite first in
dev.json. Counts come from pytest, vitest, jest, unittest, node --test and "go test -v"; for anything else give the suite
"checks": a regular expression whose one group is the number of checks that passed.

"reads" of a suite: the files and folders its answer depends on ("." is all). While their contents, all that dev.json says
about it, this script, the computer and what the commands in "tools" print (versions, installed packages, variables) are as
they were when it passed --isolated, it is not run again, for a day. The passes are in .git/dev-tests-passed, for all
worktrees; a new clone has none. Without "reads" it always runs, and so does one that reads a submodule or a linked folder.
A copy does not show all that "reads" leaves out (git history, files a suite looks for or ignores). So once a day, and after a
change in dev.json, --isolated also runs the suite where it is, after the copy: with the same number of checks. For files that
passed in a copy in the last 7 days it runs only where it is, and is compared with that pass.
"links": ignored folders a copy needs, such as web/node_modules; the copy shares them, so what a suite writes there stays.
A suite slower than "slow_suite" seconds (30) gets a line that says where its time goes and what to do. When this is stopped,
the suites that were running get their line too, with STOP, and the last line is the same: "...; slowest: NAME 12 s, NAME 3 s".
"""
import argparse, contextlib, fcntl, glob, hashlib, json, os, pathlib, random, re, shutil, signal, socket, subprocess, sys, tempfile, threading, time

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
lock, running, stopping, stopped = threading.Lock(), {}, threading.Event(), threading.Event()
PORTS = random.sample(range(20000, 32768), 12768)          # below those the kernel gives to any connection, which could take one before its suite does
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
    link = ""
    with contextlib.suppress(OSError):                     # a suite that runs beside this may remove it meanwhile
        link = "link %s " % os.readlink(p) if os.path.islink(p) else ""
        if os.path.isfile(p) and os.access(p, os.R_OK):
            return link + "%o %s" % (os.stat(p).st_mode & 0o111, hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest())
    return link + (os.urandom(8).hex() if os.path.exists(p) else "")   # what git does not list (a submodule, a linked folder) never counts as unchanged


def contents(wanted=(".",)):
    """{path: hash} of every file in the folders "wanted" that is tracked, or new and not ignored."""
    names = filter(None, git("-c", "core.quotePath=false", "ls-files", "-z", "-co", "--exclude-standard").split("\0"))
    return {n.rstrip("/"): content(os.path.join(ROOT, n)) for n in names if reads(n.rstrip("/"), wanted) and os.path.lexists(os.path.join(ROOT, n))}


def lead_back(links):
    """Where links in the folders "links" lead to in this repository (npm and pnpm workspaces): a copy reads the real files there."""
    paths = (os.path.join(d, x) for n in links for d, dirs, names in os.walk(os.path.join(ROOT, n)) for x in dirs + names)
    found = {os.path.relpath(os.path.realpath(p), os.path.realpath(ROOT)) for p in paths if os.path.islink(p) and os.path.exists(p)}
    return sorted(to for to in found if to.split("/")[0] != ".." and not reads(to, links))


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
        what = ["%s (%s)" % (n, 'git ignores it: add its folder to "links"' if git("check-ignore", n) else 'add it to "reads"') for n in missing[:3]]
        raise OSError('links in the folders of "links" (dev.json) lead to files that a copy would read unseen: %s%s'
                      % (", ".join(what), " and %d more" % (len(missing) - 3) if len(missing) > 3 else ""))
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
    while PORTS:                                           # each at most once in a run
        port = PORTS.pop()
        with socket.socket() as s, contextlib.suppress(OSError):
            s.bind(("127.0.0.1", port))
            return port
    raise OSError("no free port from 20000 to 32767")


def there(group, sig=0):
    """Somebody in the group runs. Not one that has ended and stays (Z): in a container perhaps nobody ever asks about it. Nobody to be seen there: they run."""
    states = []
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(group, sig)
        for p in glob.glob("/proc/[0-9]*/stat"):           # none on a Mac
            with contextlib.suppress(OSError):
                states.append(pathlib.Path(p).read_text(errors="replace").rsplit(")", 1)[1].split()[:3:2])
        return {s == "Z" for s, g in states if int(g) == group} != {True}


def stop(groups, seconds, reap=lambda: None):
    """TERM, and KILL for those that are not gone after so many seconds. True: there were such."""
    for sig, wait in ((signal.SIGTERM, seconds), (signal.SIGKILL, 1)):
        late, end = groups, time.monotonic() + wait
        groups = [g for g in groups if there(g, sig)]
        while groups and time.monotonic() < end:
            time.sleep(0.05)
            reap()
            groups = [g for g in groups if there(g)]
    return bool(late)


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


def run_in(tmp, suite, limit, grace, logs, only=None):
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
        with lock:                                         # one of the two stops it: a second TERM could end a trap that is removing things
            mine = not stopping.is_set() and running.pop(p.pid)
        if not mine:
            p.wait()
            stopped.wait(grace + 5)
        elif stop([p.pid], grace if p.returncode is None else 1, p.poll) and why.startswith("still"):   # 1: a server the suite left behind
            why += ", then killed after %d s more: what it had to remove may be left" % grace
        p.wait()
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
    ages, passed = {}, {}
    for f in os.listdir(kept):
        with contextlib.suppress(FileNotFoundError):               # another run was faster
            ages[f] = time.time() - os.stat(os.path.join(kept, f)).st_mtime
            if abs(ages[f]) > 7 * DAY:
                os.remove(os.path.join(kept, f))
    today = lambda f: 0 <= ages.get(f, -1) <= DAY                  # less than 0: the clock was wrong, so it counts as old
    # A record is named by key() and has the number of checks that passed in a copy, below 0 if there were not as many where it is. The
    # mark next to it, declared() + ".place", says when the suite last passed there with as many as in a copy, whatever its files were.
    marks = {s["name"]: declared(s, conf) + ".place" for s in suites if "reads" in s}
    for n, k in keys.items():
        with contextlib.suppress(OSError, ValueError):             # none, or cut short
            passed[n] = int(pathlib.Path(kept, k).read_text())
    known = {n for n in marks if today(marks[n])}
    same = {n: passed[n] for n in passed if n in known and today(keys[n]) and passed[n] > 0 and not a.force}
    for why, which in (
            ("not run, same files as when they passed --isolated (--force runs them)", same),
            ('run every time, no "reads" in dev.json', [s["name"] for s in suites if "reads" not in s and not a.force]),
            ("run where they are, as once a day: same files as when they passed --isolated", [n for n in passed if n not in same and passed[n] > 0 and not a.force]),
            ("run, their files or tools changed since they passed --isolated", [n for n in known if passed.get(n, 0) <= 0 and not a.force]),
            ("run, as they are now in dev.json they have not passed --isolated within a day", [n for n in keys if passed.get(n, 0) <= 0 and n not in known and not a.force]),
            ("no pass of --isolated with these files, so nothing to compare the number of checks with", [n for n in keys if n not in passed and a.force and not a.isolated])):
        if which:
            print("  %s: %s" % (why, ", ".join(which)))
    if not a.only and os.path.exists(ok_file):
        os.remove(ok_file)                                         # from here on only a new pass counts
    todo = [s for s in suites if s["name"] not in same]
    done, t0, grace = {}, time.monotonic(), min(100, float(conf.get("stop_seconds", 100)))
    only = (files, conf.get("links", []), lead_back(conf.get("links", [])) if a.isolated else [])

    def worker():
        while not stopping.is_set():
            with lock:
                if not todo:
                    return
                s = todo.pop(0)
            n, runs = s["name"], []
            copied = a.isolated and n in keys and (a.force or passed.get(n, 0) <= 0)
            here = not copied or n not in known or n in passed      # in passed: --force, or not as many last time
            for where in [only] * copied + [None] * here:          # one after the other: a suite may have a port or a database of its own
                runs.append(run(s, s.get("timeout", conf.get("suite_timeout", 600)), grace, logs, where))
                if runs[-1]["why"]:
                    break
            r = {**runs[-1], "sec": sum(x["sec"] for x in runs), "cpu": sum(x["cpu"] for x in runs)}
            there, cut = runs[0]["n"] if copied else abs(passed.get(n, r["n"])), stopping.is_set() and r["why"]
            differ = not r["why"] and r["n"] != there
            if differ:
                r["why"] = '%d checks here, %d in a copy with only its "reads": it skips or does not find what they leave out (--isolated runs both again)' % (r["n"], there)
            with lock:
                done[n] = r
                if r["why"] and not cut:                           # passed before, and now it does not: at once, a Ctrl-C may follow
                    for f in [ok_file] + [os.path.join(kept, k) for k in os.listdir(kept) if k.rpartition("-")[0] == n]:
                        pathlib.Path(f).unlink(missing_ok=True)
                print("  %-16s %s %4d checks %6.1f s, CPU %5.1f s%s" % (n, "STOP" if cut else "FAIL" if r["why"] else "ok  ", r["n"], r["sec"], r["cpu"],
                                                                       "".join("  " + x for x in ("in a copy" * copied + ", then here" * (len(runs) > 1), r["why"]) if x)), flush=True)
                if runs[-1]["why"] and copied and len(runs) == 1 and not cut and r["log"] != "nothing":
                    print('    it had only the files in its "reads" (dev.json): if a file is missing below, add it there', flush=True)
                if runs[-1]["sec"] > s.get("slow_suite", conf.get("slow_suite", 30)):
                    print("    slow: " + advice(s, runs[-1]["sec"], runs[-1]["cpu"]), flush=True)
            # At once, so that a check that is stopped goes on from here next time. What changed under the suite while it ran does not count
            if (differ or not r["why"]) and (copied or n in passed) and not runs[0]["moved"] and key(s, conf, contents(s["reads"]), tools) == keys[n]:
                pathlib.Path(kept, keys[n]).write_text(str(-there if differ else there))
                if here and not differ:
                    pathlib.Path(kept, marks[n]).touch()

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
        with contextlib.suppress(OSError):                         # the terminal may be gone: they must be stopped all the same
            if groups:
                print("stopping: what runs gets up to %d s to remove what it made" % grace, flush=True)
        stop(groups, grace)
        stopped.set()
        for t in threads:
            t.join()
        sec, total = time.monotonic() - t0, sum(r["n"] for r in done.values()) + sum(same.values())
        bad = [n for n in done if done[n]["why"]] + sorted({s["name"] for s in suites} - set(done) - set(same))
        for n, r in done.items():
            if r["why"]:
                print("\n--- %s: the end of %s" % (n, r["log"]), *r["text"].splitlines()[-25:], sep="\n")
        slowest = ", ".join("%s %.0f s" % (n, done[n]["sec"]) for n in sorted(done, key=lambda n: -done[n]["sec"])[:3])
        print("%s: %d checks in %.0f s%s%s" % ("stopped" if sys.exc_info()[0] else "FAILED" if bad else "passed", total, sec,
                                               ", problems in " + ", ".join(bad) if bad else "", "; slowest: " + slowest if slowest else ""), flush=True)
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
