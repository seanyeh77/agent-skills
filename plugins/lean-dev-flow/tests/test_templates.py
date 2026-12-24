#!/usr/bin/env python3
"""python3 test_templates.py: the project templates in a small repository, with mistakes planted on purpose."""
import importlib.util, io, json, os, pathlib, re, shutil, signal, socket, subprocess, tempfile, time, unittest, unittest.mock
os.environ["LEAN_DEV_FLOW_LOG"] = "off"   # the hooks run by these tests do not count as real use

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATES = os.path.join(HERE, "..", "skills", "lean-dev-flow", "templates")
ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
SLICE = "devcappedtest%d.slice" % os.getpid()   # not the one real runs share: a test must not change their limit
ENV["CAPPED_SLICE"] = SLICE
OWN = "47.%07d" % os.getpid()      # what the sleeps of these tests are found by, 47.11.. in their text: not those of another run beside this one


def tearDownModule():
    if shutil.which("systemctl"):
        for what in ("stop", "revert"):
            subprocess.run(["systemctl", "--user", what, SLICE], capture_output=True)


class Project(unittest.TestCase):
    def setUp(self):
        self.top = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.top, True)
        self.dir = os.path.join(self.top, "app")
        shutil.copytree(TEMPLATES, self.dir)
        self.sh("git init -q -b main && git init -q --bare -b main ../origin.git && git remote add origin ../origin.git")
        self.conf(tests=[{"name": "a", "run": "echo 3 passed in 0.1s"}, {"name": "b", "run": "echo 4 passed in 0.1s"}])

    def sh(self, cmd, want=0, **env):
        r = subprocess.run(cmd, shell=True, cwd=self.dir, env={**ENV, **env}, capture_output=True, text=True, timeout=60)
        if want is not None:
            self.assertEqual(r.returncode, want, cmd + "\n" + r.stdout + r.stderr)
        return r.stdout + r.stderr

    def conf(self, commit=True, **kw):
        p = os.path.join(self.dir, "dev.json")
        with open(p) as f:
            c = {**json.load(f), **kw}
        with open(p, "w") as f:
            f.write(json.dumps(c).replace("47.11", OWN))
        if commit:
            self.commit()

    def write(self, path, text):
        with open(os.path.join(self.dir, path), "w") as f:
            f.write(text)

    def commit(self):
        self.sh("git add -A && git commit -q --allow-empty -m x")

    # --- run_tests.py
    def suites(self, *runs, want=0, args="", **kw):
        self.conf(tests=[{"name": "s%d" % i, "run": r} if isinstance(r, str) else r for i, r in enumerate(runs)], **kw)
        return self.sh("scripts/run_tests.py " + args, want)

    def test_passes_and_stays_short(self):
        out = self.suites("seq 1 500; echo 3 passed in 0.1s", "echo 4 passed in 0.1s")
        self.assertIn("passed: 7 checks", out)
        self.assertLess(len(out.splitlines()), 5)

    def test_failures_are_never_a_pass(self):
        for run, why in (("echo 3 passed in 0.1s; exit 1", "exit code 1"), ("true", 'checked nothing that can be counted: if it did, give it "checks"'), ("echo 0 passed in 0.1s", "checked nothing"),
                         ("nosuchcommand", "exit code 127"), ("kill -9 $$", "exit code -9"),
                         ("echo 'Ran 5 tests in 1s'; echo 'OK (skipped=5)'", "checked nothing")):
            self.assertIn(why, self.suites("echo 1 passed in 0.1s", run, want=1), run)
        self.assertIn("still running", self.suites("sleep 30", want=1, suite_timeout=1))

    def test_counts_of_the_usual_runners(self):
        for text, n in (("= 12 passed, 2 skipped in 0.1s =", 12), (" Test Files  3 passed (3)\n      Tests  2 skipped | 41 passed (43)", 41),
                        ("Tests:       1 skipped, 9 passed, 10 total", 9), ("Ran 5 tests in 0.1s\n\nOK (skipped=2)", 3), ("# tests 8\n# pass 7", 7),
                        ("--- PASS: TestA (0.00s)\n    --- PASS: TestA/b (0.00s)", 2), ("\x1b[32m6 passed\x1b[0m in 0.1s", 6),
                        ("1 passed in 0.1s\n2 passed in 0.1s", 3), ("99 passed\nRan 2 tests in 0.1s\n\nOK", 2)):
            self.write("out.txt", text)
            self.assertIn("%d checks in" % n, self.suites("cat out.txt"), text)

    def test_hidden_failures(self):
        for run, why in (("(echo 1 passed in 0.1s; exit 1) | tail -5", "exit code 1"), ("false; echo 1 passed in 0.1s", "exit code 1"),
                         ("echo 1 failed, 5 passed in 0.1s", "reports failures"), ("printf '# pass 3\\n# fail 1\\n'", "reports failures"),
                         ("printf 'Ran 5 tests in 1s\\n\\nFAILED (failures=1)\\n'", "reports failures"),
                         ("echo 0 passed in 0.1s; echo 5 passed in 0.1s", "one of its 2 parts")):
            self.assertIn(why, self.suites(run, want=1), run)
        self.assertIn("its own name", self.suites({"name": "a", "run": "true"}, {"name": "a", "run": "echo 1 passed in 0.1s"}, want=1))

    def test_own_count(self):
        self.assertIn("passed: 12 checks", self.suites({"name": "a", "run": "echo all 12 fine", "checks": r"all (\d+) fine"}))

    def test_limits(self):
        self.assertIn("at least 9 checks", self.suites("echo 8 passed in 0.1s", want=1, min_checks=9))
        self.assertIn("slower than the limit", self.suites("sleep 1.2; echo 8 passed in 0.1s", min_checks=1, max_seconds=1))

    def test_a_suite_over_the_memory_limit_is_killed_and_the_rest_goes_on(self):
        if "no limit" in self.sh("sh scripts/capped.sh true"):
            self.skipTest("no systemd of the user")
        eat = "python3 -c 'b = bytearray(b\"x\") * (200 << 20)'; echo 1 passed in 0.1s"
        out = self.suites(eat, "cat /proc/self/cgroup; echo 2 passed in 0.1s", want=1, memory="64M")
        self.assertRegex(out, r"s0 +FAIL .*exit code 137, killed: perhaps over \"memory\" in dev.json")
        self.assertRegex(out, r"s1 +ok ")
        self.assertIn(SLICE, self.sh("cat .git/dev-tests/s1.log"))
        self.assertIn("passed: 3 checks", self.suites(eat, "echo 2 passed in 0.1s", memory="1G"))

    def test_what_is_wrong_with_the_limit_is_said_once(self):
        out = self.suites("echo 1 passed in 0.1s", "echo 2 passed in 0.1s", memory="nonsense")
        self.assertEqual(out.count("using 50%"), 1, out)
        self.assertIn("passed: 3 checks", out)

    def test_suites_run_at_once_and_apart(self):
        t = time.time()
        self.suites(*["sleep 1; echo $TEST_PORT $TEST_TMP >> ../seen; echo 1 passed in 0.1s"] * 3, jobs=3)
        self.assertLess(time.time() - t, 2.6)
        with open(os.path.join(self.top, "seen")) as f:
            rows = [x.split() for x in f]
        self.assertEqual([len({r[i] for r in rows}) for i in (0, 1)], [3, 3])
        self.assertFalse(any(os.path.exists(r[1]) for r in rows))

    def test_who_waits_for_whom(self):
        """One run of everything, held open in the worktree "one", and what others start meanwhile."""
        self.conf(tests=[{"name": "a", "run": "echo 1 passed in 0.1s"},
                         {"name": "b", "run": "echo >> ../started; until [ -e ../go ]; do sleep 0.05; done; echo 1 passed in 0.1s"}])
        self.sh("git worktree add -q -b one ../one && git worktree add -q -b two ../two")
        def start(where, *args):
            p = subprocess.Popen(["scripts/run_tests.py", *args], cwd=os.path.join(self.top, where), env=ENV, stdout=subprocess.PIPE, text=True)
            self.addCleanup(p.wait)
            self.addCleanup(p.terminate)
            self.addCleanup(p.stdout.close)
            return p
        runs = [start("one")]
        while not os.path.exists(os.path.join(self.top, "started")):
            time.sleep(0.02)
        for where in ("two", "app"):                                            # another worktree, and the main checkout
            out = self.sh("cd ../%s && timeout 20 scripts/run_tests.py --only a" % where)
            self.assertIn("passed: 1 checks", out)
            self.assertNotIn("waiting", out)
        for where, args in (("one", ["--only", "a"]), ("two", [])):             # the same logs; everything twice
            runs.append(start(where, *args))
            self.assertIn("waiting for another test run", runs[-1].stdout.readline(), where)
        out = self.sh("cd ../two && timeout 20 scripts/run_tests.py --only a")   # while everything waits there, a part still runs
        self.assertIn("passed: 1 checks", out)
        self.assertNotIn("waiting", out)
        self.assertIsNone(runs[1].poll())                                       # it came before that run and has not ended: it does wait
        with open(os.path.join(self.top, "started")) as f:
            self.assertEqual(len(f.readlines()), 1)                             # nor has the second run of everything begun
        self.write("../go", "")
        for p in runs:
            self.assertIn("passed: ", p.communicate(timeout=30)[0])
            self.assertEqual(p.returncode, 0)

    def test_a_pass_another_run_removed_meanwhile(self):
        self.suites("echo 1 passed in 0.1s")
        os.symlink("gone", os.path.join(self.dir, ".git", "dev-tests-passed", "s0-gone"))      # listed, but not there when looked at
        self.sh("scripts/run_tests.py")

    def alive(self, mark):      # anchored: a shell whose command line contains the text matches as well
        return subprocess.run(["pgrep", "-f", mark.replace("47.11", OWN)], capture_output=True).returncode == 0

    def test_nothing_keeps_running(self):
        self.suites("sleep 47.1101 & echo 1 passed in 0.1s")
        self.assertFalse(self.alive("^sleep 47.1101"))
        self.conf(tests=[{"name": "x%d" % i, "run": "sleep 47.1102"} for i in range(4)])
        for sig, rc in ((signal.SIGINT, 130), (signal.SIGTERM, 143)):
            p = subprocess.Popen(["scripts/run_tests.py"], cwd=self.dir, env=ENV, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            while not self.alive("^sleep 47.1102"):
                time.sleep(0.05)
            p.send_signal(sig)
            self.assertEqual(p.wait(10), rc)
            self.assertFalse(self.alive("^sleep 47.1102"))

    def test_second_interrupt_does_not_stop_the_cleaning_up(self):
        self.conf(tests=[{"name": "x", "run": "trap '' TERM; echo $TEST_TMP > ../tmp; mkdir $TEST_TMP/ro; chmod 500 $TEST_TMP/ro; while :; do sleep 0.3; done # 47.1103"}], stop_seconds=1)
        p = subprocess.Popen(["scripts/run_tests.py"], cwd=self.dir, env=ENV, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        def tmp():
            try:
                with open(os.path.join(self.top, "tmp")) as f:
                    return f.read().strip()
            except OSError:
                return ""
        while not tmp():
            time.sleep(0.05)
        time.sleep(0.2)
        for sig in (signal.SIGHUP, signal.SIGINT, signal.SIGINT):
            p.send_signal(sig)
            time.sleep(0.1)
        self.assertEqual(p.wait(10), 129)
        self.assertFalse(os.path.exists(tmp()))
        self.assertFalse(self.alive("^bash -e -o pipefail -c .*47.1103"))

    # What takes a container down: slowly, once, and a second TERM ends it halfway. As a program of its own, below a shell that a TERM ends at once
    TAKES = ("trap 'exit 143' TERM; trap 'echo down >> ../log; sleep 1.5; test -d $TEST_TMP && echo gone >> ../log' EXIT\n"
             "echo 1 passed in 0.1s; echo up >> ../up; for i in $(seq 400); do sleep 0.1; done\n")

    def told_to_stop(self, n, sig=signal.SIGTERM, until="up", **kw):
        """run_tests.py is told to stop when n suites have written a line in the file "until"; then its status, what it said, and the log."""
        self.write("../takes.sh", self.TAKES)
        self.conf(tests=[{"name": "s%d" % i, "run": "bash ../takes.sh; true"} for i in range(n)], jobs=n, **kw)
        p = subprocess.Popen("exec scripts/run_tests.py", shell=True, cwd=self.dir, env=ENV, stdout=subprocess.PIPE, text=True)
        self.addCleanup(p.stdout.close)
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)                                    # first: when it hangs, that is the failure
        f, end = pathlib.Path(self.top, until), time.time() + 30
        while not f.exists() or len(f.read_text().split()) < n:
            self.assertLess(time.time(), end)
            time.sleep(0.05)
        if sig == signal.SIGHUP:
            p.stdout.close()                                       # nobody reads any more, as when the terminal is closed
        p.send_signal(sig)
        out = "" if p.stdout.closed else p.stdout.read()
        return p.wait(30), out, pathlib.Path(self.top, "log").read_text()

    def test_a_suite_out_of_time_gets_the_time_to_remove_what_it_made(self):
        self.write("../takes.sh", self.TAKES)
        out = self.suites("bash ../takes.sh; true", want=1, suite_timeout=1)
        self.assertEqual(pathlib.Path(self.top, "log").read_text(), "down\ngone\n", out)
        self.assertRegex(out, r"still running after 1 s\n")

    def test_stopped_all_do_at_the_same_time(self):
        rc, out, log = self.told_to_stop(2)
        self.assertEqual((rc, log), (143, "down\ndown\ngone\ngone\n"), out)
        self.assertIn("up to 100 s to remove", out)

    def test_stopped_while_one_out_of_time_does(self):
        self.assertEqual(self.told_to_stop(1, until="log", suite_timeout=1)[2], "down\ngone\n")

    def test_stopped_when_nobody_reads_what_it_says(self):
        self.assertEqual(self.told_to_stop(1, signal.SIGHUP)[2], "down\ngone\n")

    @unittest.skipUnless(os.path.exists("/proc/self/stat"), "Linux only")
    def test_what_has_ended_is_not_waited_for_where_nobody_asks_about_it(self):
        """As in a container whose first program is `tail -f /dev/null`."""
        self.write("../first.py", "import ctypes, subprocess, sys, time\nctypes.CDLL(None).prctl(36, 1)\np = subprocess.Popen(sys.argv[1:])\n"
                   "while p.poll() is None: time.sleep(0.05)\nsys.exit(p.returncode)\n")
        self.write("../takes.sh", self.TAKES)
        self.conf(tests=[{"name": "s", "run": "bash ../takes.sh; true"}], suite_timeout=1)
        out = self.sh("timeout 40 python3 ../first.py scripts/run_tests.py", want=1)   # want: not 124
        self.assertEqual(pathlib.Path(self.top, "log").read_text(), "down\ngone\n", out)
        self.assertNotIn("then killed", out)

    def test_one_that_does_not_stop_is_killed_and_that_is_said(self):
        out = self.suites("trap '' TERM; echo 1 passed in 0.1s; while :; do sleep 0.1; done # %s" % self.top, want=1, suite_timeout=1, stop_seconds=1)
        self.assertIn("still running after 1 s, then killed after 1 s more: what it had to remove may be left", out)
        self.assertFalse(self.alive("^bash -e -o pipefail -c .*" + self.top))

    def test_no_port_left_is_a_failure(self):
        p = pathlib.Path(self.dir, "scripts/run_tests.py")
        text = p.read_text().replace("random.sample(range(20000, 32768), 12768)", "[]")
        self.assertNotEqual(text, p.read_text())
        p.write_text(text)
        self.assertIn("could not be started: no free port", self.suites("echo 1 passed in 0.1s", want=1))

    def test_who_is_there(self):
        """What /proc shows of a group: only when all of it has ended is nobody there."""
        spec = importlib.util.spec_from_file_location("run_tests", os.path.join(TEMPLATES, "scripts", "run_tests.py"))
        m = importlib.util.module_from_spec(spec)
        with unittest.mock.patch("sys.stdout", io.TextIOWrapper(io.BytesIO())), unittest.mock.patch.dict(os.environ):
            spec.loader.exec_module(m)
        for shown, want in (([], True), (["1 (a) S 1 8 8"], True), (["1 (a) Z 1 7 7", "2 (b) S 1 8 8"], False), (["1 (a) Z 1 7 7", "2 (x) y) R 1 7 7"], True)):
            with tempfile.TemporaryDirectory() as d, self.subTest(shown), unittest.mock.patch.object(m.os, "killpg"):
                files = [os.path.join(d, str(i)) for i in range(len(shown))]
                for f, s in zip(files, shown):
                    pathlib.Path(f).write_text(s)
                with unittest.mock.patch.object(m.glob, "glob", lambda _: files):
                    self.assertIs(m.there(7), want)

    def test_a_server_left_behind_does_not_hold_up_a_pass(self):
        t0 = time.time()
        self.suites("(trap '' TERM; exec sleep 47.1105) & echo 1 passed in 0.1s")
        self.assertLess(time.time() - t0, 10)
        self.assertFalse(self.alive("^sleep 47.1105"))

    def test_ports_are_not_those_any_connection_may_get(self):
        self.suites(*["echo $TEST_PORT >> ../ports; echo 1 passed in 0.1s"] * 12, jobs=4)
        ports = [int(x) for x in pathlib.Path(self.top, "ports").read_text().split()]
        self.assertEqual(len(set(ports)), 12)
        self.assertTrue(all(20000 <= p < 32768 for p in ports), ports)

    def test_a_port_in_use_is_passed_over(self):
        with socket.socket() as used, socket.socket() as other:
            for s in (used, other):
                s.bind(("127.0.0.1", 0))
            free = other.getsockname()[1]
            other.close()
            p = pathlib.Path(self.dir, "scripts/run_tests.py")
            text = p.read_text().replace("random.sample(range(20000, 32768), 12768)", "[%d, %d]" % (free, used.getsockname()[1]))
            self.assertNotEqual(text, p.read_text())
            p.write_text(text)
            self.suites("echo $TEST_PORT > ../port; echo 1 passed in 0.1s")
        self.assertEqual(int(pathlib.Path(self.top, "port").read_text()), free)

    def test_if_needed_after_a_later_failure(self):
        self.suites("test ! -e ../broken; echo 1 passed in 0.1s")
        self.write("../broken", "")
        self.sh("scripts/run_tests.py", 1)
        self.assertNotIn("already", self.sh("scripts/run_tests.py --if-needed", 1))

    def test_untracked_files_count_whatever_git_is_set_to(self):
        self.sh("git config status.showUntrackedFiles no")
        self.suites("echo 1 passed in 0.1s")
        self.write("new.txt", "x")
        self.assertNotIn("already", self.sh("scripts/run_tests.py --if-needed"))
        self.assertIn("uncommitted", self.sh("scripts/push.py", 1))

    def test_if_needed(self):
        one = "echo run >> ../runs; echo 1 passed in 0.1s"
        self.suites(one)
        self.assertIn("already passed", self.sh("scripts/run_tests.py --if-needed"))
        self.assertNotIn("already passed", self.sh("scripts/run_tests.py --if-needed --force"))
        self.write("new.txt", "x")
        self.assertNotIn("already", self.sh("scripts/run_tests.py --if-needed"))      # not committed
        self.commit()
        self.assertNotIn("already", self.sh("scripts/run_tests.py --if-needed"))
        self.suites(one, "false", want=1)
        self.sh("scripts/run_tests.py --only s0")
        self.assertNotIn("already", self.sh("scripts/run_tests.py --if-needed", 1))

    def reading(self, run="echo x >> ../runs; echo 3 passed in 0.1s", *files, **kw):
        """A suite that names `files` in "reads". It may run in a copy, where ".." is another folder."""
        self.conf(commit=False, tests=[{"name": "a", "run": run.replace("../", self.top + "/"), "reads": list(files or ["in"])}], **{"tools": ["cat ../tool"], **kw})

    def ran(self, args="--isolated", want=0, **env):
        """1 if the suite ran in the call (where() tells where), and what was printed."""
        runs = os.path.join(self.top, "runs")
        n = os.path.getsize(runs) if os.path.exists(runs) else 0
        out = self.sh("scripts/run_tests.py " + args, want, **env)
        return int((os.path.getsize(runs) if os.path.exists(runs) else 0) > n), out

    def test_a_suite_runs_again_when_what_it_reads_changed(self):
        self.write("in", "1"); self.write("other", "1"); self.write("../tool", "1")
        self.reading()
        self.assertEqual([self.ran()[0], self.ran()[0]], [1, 0])
        self.assertIn("passed: 3 checks", self.ran()[1])                    # still counted
        self.assertIn("not run, same files as when they passed --isolated (--force runs them): a\n", self.ran()[1])
        self.write("other", "2")
        self.assertEqual(self.ran()[0], 0)
        for f, text in (("in", "2"), ("../tool", "2")):
            self.write(f, text)
            self.assertEqual([self.ran()[0], self.ran()[0]], [1, 0], f)
        self.assertEqual(self.ran("--isolated --force")[0], 1)
        self.sh("chmod +x in")
        self.assertEqual(self.ran()[0], 1)
        self.sh("echo '# x' >> scripts/run_tests.py")
        self.assertEqual([self.ran()[0], self.ran()[0]], [1, 0])
        self.sh("touch -d '25 hours ago' .git/dev-tests-passed/*")
        self.assertEqual(self.ran()[0], 1)
        self.reading("echo x >> ../runs; echo 4 passed in 0.1s")            # another command
        self.assertEqual(self.ran()[0], 1)

    def test_a_folder_is_not_a_prefix_and_new_files_count(self):
        self.sh("mkdir src srcs; touch src/a srcs/a ../tool")
        self.reading("echo x >> ../runs; echo 3 passed in 0.1s", "src/")
        self.assertEqual(self.ran()[0], 1)
        self.write("srcs/b", "")
        self.assertEqual(self.ran()[0], 0)
        self.write("src/b", "")
        self.assertEqual(self.ran()[0], 1)

    def test_a_folder_written_another_way(self):
        self.sh("mkdir src; touch ../tool")
        for i, way in enumerate(("./src", "src/.", "src//", ".")):
            self.write("src/a", "new %d" % i)
            self.reading("echo x >> ../runs; echo 3 passed in 0.1s", way)
            self.assertEqual([self.ran()[0], self.ran()[0]], [1, 0], way)
            self.write("src/a", "changed %d" % i)
            self.assertEqual(self.ran()[0], 1, way)

    def test_links_count_with_what_they_lead_to(self):
        self.sh("touch ../tool; echo 1 > ../real; echo 1 > ../same; ln -s ../real l; mkdir ../folder; ln -s ../folder f")
        self.reading("echo x >> ../runs; echo 3 passed in 0.1s", "l")
        self.assertEqual([self.ran()[0], self.ran()[0]], [1, 0])
        self.write("../real", "2")
        self.assertEqual([self.ran()[0], self.ran()[0]], [1, 0])
        self.write("../same", "2"); self.sh("ln -sfn ../same l")
        self.assertEqual(self.ran()[0], 1)
        self.reading("echo x >> ../runs; echo 3 passed in 0.1s", "f")       # to a folder: git does not say what is in it
        self.assertEqual([self.ran()[0], self.ran()[0]], [1, 1])

    def test_a_repository_inside_always_runs(self):
        self.sh("touch ../tool; git init -q sub && cd sub && echo 1 > f && git add f && git commit -qm x")
        self.reading("echo x >> ../runs; test -e sub/f; echo 3 passed in 0.1s", "."); self.sh("ln -s nowhere sub/broken")
        self.assertEqual([self.ran()[0], self.ran()[0]], [1, 1])
        self.assertIn("ok ", self.ran("--isolated")[1])

    def test_a_tool_that_fails_or_speaks_on_stderr(self):
        self.write("in", "1"); self.write("../tool", "1")
        self.reading(tools=["cat ../tool >&2"])
        self.assertEqual([self.ran()[0], self.ran()[0]], [1, 0])
        self.write("../tool", "2")
        self.assertEqual(self.ran()[0], 1)
        self.reading(tools=["nosuchtool --version | cat"])
        self.assertEqual([self.ran()[0], self.ran()[0]], [1, 1])
        self.assertIn("nosuchtool", self.ran()[1])
        self.reading("echo x >> ../runs; echo 3 passed in 0.1s; test ! -e ../broken", tools=["cat ../tool"])
        self.ran()
        self.sh("mv ../tool ../gone; touch ../broken")
        self.ran(want=1)                                                    # tool and suite fail at once
        self.sh("mv ../gone ../tool; rm ../broken")
        self.assertEqual(self.ran()[0], 1)

    def test_a_link_to_what_cannot_be_read(self):
        self.sh("touch ../tool; echo 1 > ../real; ln -s ../real l; chmod 000 ../real")
        self.reading("echo x >> ../runs; echo 3 passed in 0.1s", "l")
        self.assertEqual([self.ran()[0], self.ran()[0]], [1, 1])

    def test_git_of_a_hook_does_not_lead_out_of_the_copy(self):
        self.write("in", "1"); self.write("../tool", "")
        self.reading("case $PWD in */copy) git add -A; git commit -q --allow-empty -m y;; esac; echo 3 passed in 0.1s"); self.commit()
        before = self.sh("git rev-parse HEAD; git status --porcelain")
        self.assertIn("ok ", self.ran("--isolated", GIT_DIR=self.dir + "/.git", GIT_INDEX_FILE=self.dir + "/.git/index")[1])
        self.assertEqual(self.sh("git rev-parse HEAD; git status --porcelain"), before)

    def test_a_link_with_a_full_path_stays_in_the_copy(self):
        self.write("in", "1"); self.write("real", "1"); self.write("../tool", "")
        self.sh('ln -s "$PWD/real" l')
        self.reading("case $PWD in */copy) echo 2 > l;; esac; echo 3 passed in 0.1s", "l", "real")
        self.assertIn("ok ", self.ran("--isolated")[1])
        with open(os.path.join(self.dir, "real")) as f:
            self.assertEqual(f.read(), "1")
        self.reading("cat l; echo 3 passed in 0.1s", "l")
        self.assertIn("No such file", self.ran("--isolated", want=1)[1])

    def test_a_copy_that_fails_leaves_nothing_and_says_why(self):
        self.sh("mkdir ../t web; touch web/a ../tool")
        self.reading("true", "web", links=["web"])
        self.assertIn("could not be started: [Errno 17]", self.ran("--isolated", want=1, TMPDIR=self.top + "/t")[1])
        self.sh("mkdir ../bin; printf '#!/bin/sh\\n[ \"$1\" != init ] && exec /usr/bin/git \"$@\"\\n' > ../bin/git; chmod +x ../bin/git")
        self.reading("true", "web", links=[])
        self.assertIn("could not be started: Command", self.ran("--isolated", want=1, TMPDIR=self.top + "/t", PATH=self.top + "/bin:" + os.environ["PATH"])[1])
        self.assertEqual(os.listdir(self.top + "/t"), [])

    def test_odd_names_and_a_record_cut_short(self):
        self.sh("mkdir src; touch ../tool")
        with open(os.path.join(self.dir, "src").encode() + b"/\xff_test.py", "w"):
            pass
        self.reading("echo x >> ../runs; echo 3 passed in 0.1s", "src")
        self.ran()
        self.sh("for f in .git/dev-tests-passed/*; do : > $f; done")
        self.assertEqual([self.ran()[0], self.ran()[0]], [1, 0])

    def test_a_failure_takes_the_pass_back_at_once(self):
        self.write("in", "1"); self.write("../tool", "")
        slow = {"name": "b", "run": "test ! -e %s/broken || sleep 47.1104; echo 1 passed in 0.1s" % self.top, "reads": ["in"]}
        self.conf(jobs=1, tools=["cat ../tool"], tests=[{"name": "a", "run": "echo 3 passed in 0.1s; test ! -e %s/broken" % self.top, "reads": ["in"]}, slow])
        self.ran()
        self.write("../broken", "")
        p = subprocess.Popen(["scripts/run_tests.py", "--force"], cwd=self.dir, env=ENV, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        while not self.alive("^sleep 47.1104"):
            time.sleep(0.05)
        p.send_signal(signal.SIGINT)
        self.assertEqual(p.wait(10), 130)
        self.assertNotIn("not run", self.ran("--only a --isolated", want=1)[1])

    def test_a_failure_in_the_copy_takes_the_pass_back(self):
        self.write("in", "1"); self.write("secret", "1"); self.write("../tool", "")
        self.reading("echo x >> ../runs; cat secret; echo 3 passed in 0.1s"); self.commit()
        self.ran("")
        self.assertIn("already", self.ran("--if-needed")[1])
        self.ran("--isolated", want=1)
        self.assertEqual(self.ran("--if-needed")[0], 1)

    def test_what_is_not_kept_as_passed(self):
        self.write("in", "1"); self.write("../tool", "1")
        self.reading("echo x >> ../runs; echo 3 passed in 0.1s; exit 1")
        self.assertEqual([self.ran(want=1)[0], self.ran(want=1)[0]], [1, 1])
        self.reading("echo x >> ../runs; echo more >> ../app/in; echo 3 passed in 0.1s")   # its files change while it runs
        for _ in range(2):
            self.write("in", "1")                                           # back to what it was at the start
            self.assertEqual(self.ran()[0], 1)
        self.reading("echo x >> ../runs; echo 3 passed in 0.1s; test ! -e ../broken")
        self.assertEqual([self.ran()[0], self.ran()[0]], [1, 0])
        self.write("../broken", "")
        self.ran("--force", want=1)
        self.assertEqual(self.ran(want=1)[0], 1)                            # the pass from before does not count any more

    def test_reads_that_cannot_be_right(self):
        self.sh("mkdir data; echo data > .gitignore; echo 1 > data/x")
        for wrong in (["nosuch"], ["data"], [""], [], "dev.json"):
            self.conf(commit=False, tests=[{"name": "a", "run": "true", "reads": wrong}])
            self.assertIn("each entry a file or folder that git does not ignore (", self.ran(want=1)[1])
        self.conf(commit=False, tests=[{"name": "a", "run": "true", "reads": ["."]}])
        p = os.path.join(self.dir, "dev.json")
        with open(p) as f:
            c = json.load(f)
        c.pop("tools")
        self.write("dev.json", json.dumps(c))
        self.assertIn('add "tools"', self.ran(want=1)[1])

    def test_isolated_finds_a_file_that_is_not_named(self):
        self.sh("mkdir -p src web/node_modules/x; touch src/a secret ../tool; echo node_modules > .gitignore")
        one = "test -e src/a; test -d web/node_modules/x; git log -1 >/dev/null; echo 1 passed in 0.1s"
        self.reading(one, "src", links=["web/node_modules"])
        self.assertIn("ok ", self.ran("--isolated")[1])
        self.reading(one + "; cat secret", "src", links=["web/node_modules"])
        self.assertIn("ok ", self.ran("")[1])                               # passes here, and that is not kept
        out = self.ran("--isolated", want=1)[1]
        self.assertIn("secret: No such file", out)
        self.assertIn('"reads"', out)
        self.assertTrue(os.path.isdir(os.path.join(self.dir, "web/node_modules/x")))

    def test_only_a_pass_in_a_copy_is_kept(self):
        self.write("../tool", "1")
        self.write("in", "echo 3 passed in 0.1s")
        self.reading("echo x >> ../runs; bash in")
        self.assertEqual([self.ran("")[0], self.ran("")[0], self.ran()[0], self.ran("")[0]], [1, 1, 1, 0])
        self.write("in", "cat secret && echo 3 passed in 0.1s")             # the test begins to read a file that dev.json does not name:
        self.write("secret", "1\n")                                         # dev.json is as it was when it passed, and proves nothing about it
        self.assertEqual([self.ran("")[0], self.ran("")[0]], [1, 1])
        self.assertIn("secret: No such file", self.ran(want=1)[1])

    def test_what_dev_json_says_changed_so_it_runs_and_says_why(self):
        self.sh("mkdir l m; touch in more ../tool l/x m/x; echo '[lm]' > .gitignore")
        run, never, changed = "echo x >> ../runs; echo 3 passed in 0.1s", "  run, as they are now in dev.json they have not passed --isolated", "  run, their files or tools changed since"
        self.reading(links=["l"])
        self.assertIn(never, self.ran()[1])
        for what, args, kw in (("reads", (run, "in", "more"), {"links": ["l"]}), ("command", (run + " ", "in"), {"links": ["l"]}), ("links", (run, "in"), {"links": ["m"]}),
                               ("tools", (run, "in"), {"links": ["l"], "tools": ["cat  ../tool"]})):
            self.reading(*args, **kw)
            for flags in ("", "--isolated"):
                n, out = self.ran(flags)
                self.assertEqual((n, never in out, changed in out), (1, True, False), what + flags)
            n, out = self.ran("")
            self.assertEqual((n, "  run, " in out), (0, False), what)
        for f in ("in", "../tool"):
            self.write(f, "new")
            n, out = self.ran()
            self.assertEqual((n, never in out, changed in out), (1, False, True), f)

    def test_isolated_runs_everything_and_has_the_limits(self):
        self.write("in", "1"); self.write("secret", "1")
        tests = [{"name": "a", "run": "echo 3 passed in 0.1s", "reads": ["in"]}, {"name": "b", "run": "test -e secret; echo 4 passed in 0.1s"}]
        self.conf(tests=tests, tools=["true"])
        for total in (7, 7):
            out = self.ran()[1]
            self.assertIn("passed: %d checks" % total, out)                 # the one without "reads" too, where it is
            self.assertIn('  run every time, no "reads" in dev.json: b\n', out)
        self.assertIn("already", self.ran("--if-needed")[1])
        self.conf(tests=tests, min_checks=8)
        self.assertIn("at least 8 checks", self.ran(want=1)[1])

    COUNT = "echo x >> ../runs; echo $(ls tests more 2>/dev/null | grep -c '^.$') passed in 0.1s"

    def where(self, args="--isolated", want=0):
        """Where the suite of reading() ran in one call, in order, and what was printed."""
        out = self.sh("scripts/run_tests.py " + args, want)
        ran = re.findall(r"(?m)^  a +(?:ok|FAIL|STOP) .*?CPU +[\d.]+ s(  in a copy)?(, then here)?", out)
        return [w for copy, here in ran for w in ["copy"] * bool(copy) + ["here"] * bool(here or not copy)], out

    def test_when_it_runs_and_where(self):
        self.write("../tool", "")
        self.reading()
        def two(*args):
            return [self.where(*args)[0], self.where()[0]]
        for i, (record, mark, runs) in enumerate(((None, None, ["copy", "here"]), (23, 23, []), (25, 23, ["here"]), (23, 25, ["here"]), (25, 25, ["here"]), (24 * 6, 24 * 6, ["here"]),
                                                  (24 * 8, 23, ["copy"]), (24 * 8, 24 * 8, ["copy", "here"]), (-2, 23, ["here"]), (23, -2, ["here"]), (-24 * 30, -24 * 30, ["copy", "here"]))):
            self.write("in", str(i))
            self.sh("rm -f .git/dev-tests-passed/*")
            if record:
                self.where()
                self.aged("*", record)
                self.aged("*.place", mark)
            self.assertEqual(two(), [runs, []], (record, mark))                     # and everything is as new after it
        self.write("in", "new")
        self.aged("*.place", 23)
        self.assertEqual(two(), [["copy"], []])                                     # other files, within the day
        self.write("in", "new again")
        self.aged("*.place", 25)
        self.assertEqual(two(), [["copy", "here"], []])
        self.write("in", "and again")
        self.aged("*.place", 23)
        self.where()
        mark = [f for f in os.listdir(self.dir + "/.git/dev-tests-passed") if f.endswith(".place")]
        self.assertGreater(time.time() - os.path.getmtime(self.dir + "/.git/dev-tests-passed/" + mark[0]), 22 * 3600)       # a copy alone does not put off the run in place
        self.write("in", "newer")
        self.where("")                                                              # in place, with nothing to compare it with: proves nothing
        self.aged("*.place")
        self.assertEqual(two(), [["copy", "here"], []])
        self.aged("*")
        self.assertEqual(two(""), [["here"], []])                                   # compared with the record, by whatever run
        self.assertEqual(two("--force"), [["here"], []])

    def aged(self, what, hours=25):
        self.sh("touch -d @%d .git/dev-tests-passed/%s" % (time.time() - hours * 3600, what))

    def test_what_a_copy_does_not_show_comes_out_within_a_day(self):
        self.sh("mkdir tests more; touch tests/a tests/b in ../tool; echo ignored > .gitignore")
        history = "test -z \"$(git log --format=%s | grep WIP)\"; echo 3 passed in 0.1s"
        for run, breaks, mends in ((history, "git commit -q --allow-empty -m WIP", "git reset -q --hard HEAD~1"),
                                   ("test ! -e ignored; echo 3 passed in 0.1s", "touch ignored", "rm ignored"),
                                   ("if grep -rqs bad more; then exit 1; fi; echo 3 passed in 0.1s", "echo bad > more/x", "rm more/x"),
                                   (self.COUNT, "touch more/c", "rm more/c")):
            self.reading(run, "tests"); self.commit()
            self.where()
            self.sh(breaks)
            self.assertEqual(self.where()[0], [], run)                              # what it costs: not seen yet
            self.aged("*.place")
            self.assertEqual(self.where(want=1)[0], ["here"], run)
            self.assertEqual(len(os.listdir(self.dir + "/.git/dev-tests-passed")), int(run == self.COUNT), run)     # the count in the copy, to compare with
            self.assertEqual(self.where(want=1)[0], ["copy", "here"], run)       # and it stays like that
            self.sh(mends)

    def test_never_two_of_the_same_at_once_but_others_beside_it(self):
        self.write("in", "1"); self.write("../tool", "")
        self.conf(commit=False, jobs=2, tools=["cat ../tool"], tests=[
            {"name": "a", "run": "mkdir %s/port; sleep 0.6; rmdir %s/port; echo 3 passed in 0.1s" % (self.top, self.top), "reads": ["in"]},     # as with a fixed port
            {"name": "b", "run": "for i in $(seq 100); do [ -e %s/port ] && break; sleep 0.02; done; test -e %s/port; echo 4 passed in 0.1s" % (self.top, self.top)}])
        out = self.where()[1]
        self.assertRegex(out, r"(?m)^  a +ok +3 checks +1\.\d s, .*  in a copy, then here$")              # the time of both
        self.assertRegex(out, r"(?m)^passed: 7 checks in [12] s; slowest: a [12] s, b 0 s$")

    def test_one_of_the_two_fails(self):
        self.write("in", "1"); self.write("../tool", "")
        for bad in ("copy", "app"):
            self.reading("test $(basename $PWD) != %s || test -e ../mended; echo 3 passed in 0.1s" % bad)
            for _ in range(2):
                runs, out = self.where(want=1)
                self.assertEqual((runs, "problems in a;" in out, 'only the files in its "reads"' in out), (["copy", "here"][:2 - (bad == "copy")], True, bad == "copy"), bad)
            self.write("../mended", "")
            self.assertEqual([self.where()[0], self.where()[0]], [["copy", "here"], []])        # a failure that went away leaves nothing behind
            self.sh("rm ../mended")

    def test_not_as_many_checks(self):
        self.sh("mkdir tests more; touch tests/a tests/b more/c ../tool")
        self.reading(self.COUNT, "tests")
        for args, ran in (("--isolated", ["copy", "here"]), ("--force", ["here"]), ("--force", ["here"]), ("--isolated", ["copy", "here"]), ("--isolated", ["copy", "here"]), ("", ["here"])):
            runs, out = self.where(args, want=1)
            self.assertEqual(runs, ran, args)                                       # as long as it is true
            self.assertIn('3 checks here, 2 in a copy with only its "reads"', out)
        self.sh("mv more/c c")
        self.assertEqual([self.where()[0], self.where()[0]], [["copy", "here"], []])
        self.assertEqual([self.where("--isolated --force")[0], self.where()[0]], [["copy", "here"], []])        # also when both passed today
        for args in ("--force", ""):
            self.where()
            self.sh("touch more/c")
            self.aged("*.place")
            self.assertIn('3 checks here, 2 in a copy', self.where(args, want=1)[1])            # every run in place compares
            self.assertEqual(self.where(want=1)[0], ["copy", "here"])
            self.write("tests/d", args)                                             # another branch passes, and what dev.json says is fine again:
            self.sh("mv more/c c"); self.where(); self.sh("mv c more/c; rm tests/d")
            self.assertEqual(self.where(want=1)[0], ["copy", "here"])               # not for these files
            self.sh("rm more/c")
        self.where()
        self.sh("touch tests/e"); self.where(); self.sh("touch more/c")
        self.where("--force", want=1)                                               # what dev.json says is wrong, so files that passed today
        self.sh("rm tests/e")                                                       # run again as well, also where they are
        self.assertEqual(self.where(want=1)[0], ["copy", "here"])
        self.sh("rm more/c")
        self.sh("touch more/c")
        self.reading(self.COUNT, "tests", "more")
        self.assertEqual([self.where()[0], self.where("--force")[0], self.where()[0]], [["copy", "here"], ["here"], []])

    def test_fewer_checks_where_it_is(self):
        self.write("in", "1"); self.write("../tool", "")
        self.reading("[ $(basename $PWD) = copy ] && echo 3 passed in 0.1s || echo 2 passed in 0.1s")
        self.assertIn("2 checks here, 3 in a copy", self.where(want=1)[1])

    def test_not_as_many_only_once(self):
        """What gave another number that one time, and is in no key: the next --isolated compares two new numbers."""
        self.write("in", "1"); self.write("../tool", ""); self.write("../once", "")
        self.reading("[ $(basename $PWD) = copy ] && [ -e %s/once ] && echo 2 passed in 0.1s || echo 3 passed in 0.1s" % self.top)
        self.where(want=1)
        self.sh("rm ../once")
        out = self.where("", want=1)[1]
        self.assertIn("(--isolated runs both again)", out)
        self.assertNotIn("same files as when they passed", out)                     # they did not
        self.assertEqual([self.where()[0], self.where()[0]], [["copy", "here"], []])

    def test_stopped_after_one_suite_passed(self):
        self.write("in", "1"); self.write("../tool", "")
        slow = "[ $(basename $PWD) = copy ] || [ -e ../go ] || { echo > ../started; sleep 47.1107; }; echo 2 passed in 0.1s".replace("../", self.top + "/")
        self.conf(jobs=1, tools=["cat ../tool"], tests=[{"name": "a", "run": "echo 3 passed in 0.1s", "reads": ["in"]}, {"name": "b", "run": slow, "reads": ["in"]}])
        with subprocess.Popen(["scripts/run_tests.py", "--isolated"], cwd=self.dir, env=ENV, stdout=subprocess.PIPE, text=True) as p:
            while not os.path.exists(self.top + "/started"):
                time.sleep(0.02)
            p.send_signal(signal.SIGTERM)
            out = p.communicate(timeout=20)[0]
        self.assertRegex(out, r"(?m)^  b +STOP .*  in a copy, then here  ")          # its copy had passed
        self.assertIn(", problems in b; slowest: ", out.splitlines()[-1])
        self.assertEqual({f[0] for f in os.listdir(self.dir + "/.git/dev-tests-passed")}, {"a"})
        self.write("../go", "")
        out = self.where()[1]
        self.assertRegex(out, r"(?m)^  not run, .*: a$")
        self.assertRegex(out, r"(?m)^  b +ok .*  in a copy, then here$")

    def test_a_link_that_leads_back_into_the_repository(self):
        self.sh("mkdir -p web/node_modules/x pkg ../far; echo good > pkg/v; touch web/a ../tool ../far/f web/node_modules/x/f; mkdir -p dist/x; ln -s x dist/y; printf 'node_modules\\ndist\\n' > .gitignore; "
                "cd web/node_modules; ln -s ../../pkg pkg; ln -s x y; ln -s ../../../far far; ln -s nowhere broken")
        self.reading("grep good web/node_modules/pkg/v; echo 3 passed in 0.1s", "web", links=["web/node_modules", "dist"])
        out = self.where(want=1)[1]
        self.assertIn('lead to files that a copy would read unseen: pkg (add it to "reads")\n', out)
        self.reading("grep good web/node_modules/pkg/v; echo 3 passed in 0.1s", "web", "pkg", links=["web/node_modules", "dist"])
        self.assertEqual([self.where()[0], self.where()[0]], [["copy", "here"], []])
        self.sh("echo bad > pkg/v")
        self.where(want=1)

    def test_many_links_into_a_folder_that_git_ignores(self):
        self.sh("mkdir -p web web/node_modules; touch web/a ../tool; echo node_modules > .gitignore; for i in $(seq 9); do mkdir -p node_modules/.pnpm/p$i; ln -s ../../node_modules/.pnpm/p$i web/node_modules/p$i; done")
        self.reading("echo 3 passed in 0.1s", "web", links=["web/node_modules"])
        out = self.where(want=1)[1]
        self.assertIn(', node_modules/.pnpm/p3 (git ignores it: add its folder to "links") and 6 more\n', out)
        self.assertNotIn("p4", out)
        self.assertNotIn("it had only the files", out)                              # there was no copy
        self.reading("echo 3 passed in 0.1s", "web", links=["web/node_modules", "node_modules"])
        self.where()

    def test_a_file_that_changes_and_changes_back(self):
        self.write("in", "good"); self.write("../tool", "")
        self.conf(commit=False, jobs=1, tools=["cat ../tool"], tests=[
            {"name": "first", "run": "test ! -e ../go || echo good > in; echo 1 passed in 0.1s"},
            {"name": "a", "run": "grep good in; test ! -e %s/go || printf bad > %s/app/in; echo 3 passed in 0.1s" % (self.top, self.top), "reads": ["in"]}])
        self.where()
        self.write("in", "bad"); self.write("../go", "")
        for _ in range(2):                                                          # it passed, but not with the files it began with: not kept
            self.assertEqual(self.where()[0], ["copy"])

    def test_a_failure_counts_for_what_dev_json_said_before(self):
        self.write("in", "1"); self.write("more", "1"); self.write("../tool", "")
        run = "test ! -e ../broken; echo 3 passed in 0.1s".replace("../", self.top + "/")
        self.reading(run); self.where()
        self.write("../broken", "")
        self.reading(run, "in", "more"); self.where(want=1)
        self.reading(run)
        self.assertEqual(self.where(want=1)[0], ["copy"])

    def test_a_project_whose_check_is_force_runs_everything_where_it_is(self):
        self.write("in", "1"); self.write("secret", "1"); self.write("../tool", "")
        self.reading("echo x >> ../runs; test -e secret; echo 3 passed in 0.1s"); self.commit()     # "secret" is not named: no copy is made
        for _ in range(2):
            n, out = self.ran("--force")
            self.assertEqual((n, "passed: 3 checks" in out, "  run" in out, "in a copy" in out), (1, True, False, False))
            self.assertIn("  no pass of --isolated with these files, so nothing to compare the number of checks with: a\n", out)
        self.assertEqual(os.listdir(self.dir + "/.git/dev-tests-passed"), [])

    def test_where_the_passes_are_seen(self):
        self.write("in", "1"); self.write("../tool", "")
        self.reading(); self.commit()
        self.ran()
        for where, runs in (("git worktree add -q -b w ../w", 0), ("git clone -q . ../w", 1)):
            out = self.sh("%s && cd ../w && scripts/run_tests.py" % where)
            self.assertEqual("  run, as they are now" in out, bool(runs), where)
            self.assertEqual("  not run, " in out, not runs, where)
            self.sh("rm -rf ../w; git worktree prune; git branch -D w 2>/dev/null || true")
        if shutil.which("setarch"):                                         # .git copied to another computer: uname says something else
            self.assertIn("  run, their files or tools changed", self.sh("setarch linux32 scripts/run_tests.py"))

    def test_stopped_it_says_how_long_each_suite_ran(self):
        """TERM, as lane.sh sends at the limit: in the first suite, and in the second of three."""
        slow = {"name": "slow", "run": "echo at step 7; echo > %s/started; sleep 47.1105" % self.top}
        quick = {"name": "quick", "run": "echo 3 passed in 0.1s"}
        for tests, checks, first in (([slow, quick], 0, None), ([quick, slow, {**quick, "name": "last"}], 3, "quick")):
            self.conf(tests=tests, jobs=1)
            with subprocess.Popen(["scripts/run_tests.py"], cwd=self.dir, env=ENV, stdout=subprocess.PIPE, text=True) as p:
                while not os.path.exists(self.top + "/started"):
                    time.sleep(0.02)
                time.sleep(1.1)
                p.send_signal(signal.SIGTERM)
                out = p.communicate(timeout=20)[0]
            self.assertEqual(p.returncode, 143)
            self.assertRegex(out, r"(?m)^  slow +STOP +0 checks +[1-9]\.\d s, CPU +\d\.\d s  ")
            self.assertEqual(re.findall(r"(?m)^  (\w+) +ok  ", out), [first] if first else [])
            self.assertIn("at step 7", out)
            self.assertRegex(out.splitlines()[-1], r"^stopped: %d checks in \d+ s, problems in slow, %s; slowest: slow [1-9] s%s$"
                             % (checks, "last" if first else "quick", ", quick 0 s" if first else ""))
            os.remove(self.top + "/started")

    def test_stopped_while_the_copy_is_made(self):
        self.write("in", "1"); self.write("../tool", "")
        self.sh("mkdir ../bin; printf '#!/bin/sh\\n[ \"$1\" != init ] || { echo > %s/started; sleep 1.2; }\\nexec /usr/bin/git \"$@\"\\n' > ../bin/git; chmod +x ../bin/git" % self.top)
        self.reading()
        self.ran()
        self.write("in", "2")                                               # so that it only runs in a copy
        with subprocess.Popen(["scripts/run_tests.py", "--isolated"], cwd=self.dir, env={**ENV, "PATH": self.top + "/bin:" + ENV["PATH"]}, stdout=subprocess.PIPE, text=True, start_new_session=True) as p:
            while not os.path.exists(self.top + "/started"):
                time.sleep(0.02)
            os.killpg(p.pid, signal.SIGTERM)                                # as lane.sh does: git gets it too
            out = p.communicate(timeout=20)[0]
        self.assertEqual(p.returncode, 143)
        self.assertRegex(out, r"(?m)^  a +STOP .*  in a copy  not started yet$")
        self.assertRegex(out.splitlines()[-1], r"^stopped: 0 checks .*; slowest: a [1-9] s$")
        self.assertNotIn("only the files in", out)

    def test_a_suite_that_ends_well_when_it_is_stopped(self):
        self.conf(tests=[{"name": "a", "run": "trap 'echo 1 passed in 0.1s; exit 0' TERM; echo > %s/started; while :; do sleep 0.05; done" % self.top}])
        with subprocess.Popen(["scripts/run_tests.py"], cwd=self.dir, env=ENV, stdout=subprocess.PIPE, text=True) as p:
            while not os.path.exists(self.top + "/started"):
                time.sleep(0.02)
            p.send_signal(signal.SIGTERM)
            out = p.communicate(timeout=20)[0]
        self.assertRegex(out, r"(?m)^  a +ok +1 checks")
        self.assertRegex(out.splitlines()[-1], "^stopped: 1 checks")
        self.assertEqual(p.returncode, 143)

    def test_a_stop_does_not_take_the_pass_back(self):
        self.write("in", "1"); self.write("../tool", "")
        self.reading("echo x >> ../runs; test ! -e ../wait || sleep 47.1106; echo 3 passed in 0.1s"); self.commit()
        for args in (["--force"], ["--isolated", "--force"]):
            self.ran()
            self.write("../wait", "")
            p = subprocess.Popen(["scripts/run_tests.py", *args], cwd=self.dir, env=ENV, stdout=subprocess.DEVNULL)
            while not self.alive("^sleep 47.1106"):
                time.sleep(0.05)
            p.send_signal(signal.SIGTERM)
            self.assertEqual(p.wait(10), 143)
            self.sh("rm ../wait")
            n, out = self.ran("--if-needed")
            self.assertEqual((n, "already" in out), (0, False), args)       # that of the suite; the whole has to pass again

    def test_a_slow_suite_says_so(self):
        self.assertRegex(self.suites("sleep 1.2; echo 1 passed in 0.1s", slow_suite=1), r"(?m)^    slow \(what containers compute is not in this CPU time\).*faster-checks\.md")
        self.assertNotIn("    slow ", self.suites("echo 1 passed in 0.1s", slow_suite=1))

    # --- push.py
    def pushed(self):
        return self.sh("git ls-remote origin refs/heads/main").split("\t")[0] == self.sh("git rev-parse HEAD").strip()

    def test_push(self):
        self.sh("scripts/push.py")
        self.assertTrue(self.pushed())
        self.write("a", "b")
        self.assertIn("uncommitted", self.sh("scripts/push.py", 1))
        self.commit()
        self.sh("scripts/push.py")
        self.assertTrue(self.pushed())
        self.conf(tests=[{"name": "a", "run": "exit 1"}])
        self.assertIn("FAILED", self.sh("scripts/push.py", 1))
        self.assertFalse(self.pushed())

    def test_push_stops_at_a_secret_even_if_removed_again(self):
        key = "ghp_" + "a1B2" * 9
        self.write("a", key)
        self.commit()
        self.sh("git rm -q a && git commit -q -m z")
        out = self.sh("scripts/push.py", 1)
        self.assertIn("looks like a secret", out)
        self.assertNotIn(key, out)
        self.assertFalse(self.pushed())

    def stopped(self, why="looks like a secret"):
        out = self.sh("scripts/push.py", 1)
        self.assertIn(why, out)
        self.assertFalse(self.pushed())
        self.sh("git fetch -q && git reset -q --hard origin/main")
        return out

    def test_push_stops_at_every_way_in(self):
        key = "ghp_" + "a1B2" * 9
        self.sh("git rm -q --cached .gitignore; rm .gitignore")
        self.write(".env.example", "A=")
        self.write("plain", "A=1")
        self.write("a.css", ".task-list-item-checkbox-label-container-wide {}")
        self.write("b.txt", key + "  secret-scan: allow")
        self.commit()
        self.sh("scripts/push.py")
        self.assertTrue(self.pushed())
        self.sh("git mv plain .env && git commit -q -m x")
        self.assertIn(".env", self.stopped())
        self.sh("mkdir 設定 && echo A=1 > 設定/.env && git add -A && git commit -q -m x")
        self.stopped()
        self.sh("git commit -q --allow-empty -m 'use %s'" % key)
        self.assertNotIn(key[:12], self.stopped())
        with open(os.path.join(self.dir, "bin"), "wb") as f:
            f.write(b"\xff\xfe " + key.encode())
        self.commit()
        self.stopped()
        for name, text in (("new", key), (".env", "A=1")):                  # added only while merging
            self.sh("git checkout -q -b side && git commit -q --allow-empty -m s && git checkout -q main && git commit -q --allow-empty -m m")
            self.sh("git merge -q --no-commit --no-ff side")
            self.write(name, text)
            self.sh("git add -A && git commit -q -m merged")
            self.stopped()
            self.sh("git branch -q -D side")

    def test_push_only_what_was_tested(self):
        self.conf(tests=[{"name": "a", "run": "git commit -q --allow-empty -m sneaked; echo 1 passed in 0.1s"}])
        self.assertIn("something changed", self.sh("scripts/push.py", 1))
        self.assertEqual(self.sh("git ls-remote origin"), "")

    # --- githooks/pre-commit
    def pre_commit(self, check):
        p = os.path.join(self.dir, "githooks", "pre-commit")
        with open(p) as f:
            text = f.read()
        self.assertEqual(text.count("\ncheck=''\n"), 1)
        with open(p, "w") as f:
            f.write(text.replace("\ncheck=''\n", "\ncheck='%s'\n" % check))

    def head(self, where="."):
        return self.sh("git -C %s rev-parse HEAD" % where).strip()

    def test_pre_commit_stops_a_failing_check_here_and_in_a_worktree(self):
        self.pre_commit("test ! -e broken")
        self.commit()
        self.sh("git config core.hooksPath githooks && git worktree add -q -b lane-x ../lane")
        for where in (".", "../lane"):
            before = self.head(where)
            self.sh("cd %s && touch broken && git add -A" % where)
            out = self.sh("cd %s && git commit -q -m bad" % where, want=1)
            self.assertIn("檢查失敗（test ! -e broken）", out)
            self.assertEqual(self.head(where), before, where)                   # nothing was committed
            self.sh("cd %s && git rm -q --cached broken && rm broken && echo ok > ok && git add ok && git commit -q -m good" % where)
            self.assertNotEqual(self.head(where), before, where)                # a passing check lets it through
        self.sh("touch broken && git add -A && git commit -q --no-verify -m skipped")   # skipped: lane.sh merge's check catches it

    def test_pre_commit_as_shipped_refuses_until_filled_in(self):
        self.sh("git config core.hooksPath githooks && touch x && git add x")
        before = self.head()
        self.assertIn("check 還沒填", self.sh("git commit -q -m x", want=1))
        self.assertEqual(self.head(), before)
        other = os.path.join(self.top, "other")                                # another repository: not this hook's business
        self.sh("git init -q %s && cd %s && touch y && git add y && git commit -q -m y" % (other, other))

    def test_pre_commit_is_plain_sh_and_runnable(self):
        p = os.path.join(TEMPLATES, "githooks", "pre-commit")
        self.assertTrue(os.access(p, os.X_OK))
        with open(p) as f:
            self.assertEqual(f.readline(), "#!/bin/sh\n")
        for shell in ("sh", "dash"):
            if shutil.which(shell):
                self.sh("%s -n %s" % (shell, p))
        self.pre_commit("exit 7")
        out = self.sh("githooks/pre-commit", want=1)
        self.assertIn("檢查失敗", out)


class DevJson(unittest.TestCase):
    def test_template_shows_every_key_lane_sh_reads(self):
        with open(os.path.join(TEMPLATES, "dev.json")) as f:
            c = json.load(f)
        for key in ("lane_setup", "lane_probe", "check", "check_minutes"):
            self.assertIsInstance(c.get(key), str, key)
            self.assertTrue(c[key].strip(), key)

    def test_template_check_reuses_only_what_passed_in_a_copy(self):
        with open(os.path.join(TEMPLATES, "dev.json")) as f:
            c = json.load(f)
        self.assertEqual(c["check"], "python3 scripts/run_tests.py --isolated")
        lint = next(s for s in c["tests"] if s["name"] == "lint")
        self.assertIn("check . ", lint["run"])                              # it goes through everything, so it names everything
        self.assertEqual(lint["reads"], ["."])
        self.assertEqual(re.findall(lint["checks"], "lint: 1 ok"), ["1"])


class Named(unittest.TestCase):
    def test_every_template_the_skill_names_exists(self):
        skill = os.path.dirname(TEMPLATES)
        docs = [os.path.join(skill, "SKILL.md")] + [os.path.join(skill, "references", n)
                                                     for n in sorted(os.listdir(os.path.join(skill, "references"))) if n.endswith(".md")]
        named = set()
        for d in docs:
            with open(d, encoding="utf-8") as f:
                named |= set(re.findall(r"templates/[\w./-]*\w", f.read()))
        self.assertIn("templates/githooks/pre-commit", named)
        for n in sorted(named):     # the skill's templates, or the plugin's own
            self.assertTrue(os.path.exists(os.path.join(skill, n)) or os.path.exists(os.path.join(skill, "..", "..", n)), n)


if __name__ == "__main__":
    unittest.main()
