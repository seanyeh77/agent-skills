#!/usr/bin/env python3
# reads: skills/lean-dev-flow/templates/scripts/mutate.py
"""python3 test_mutate.py: the four results, the exit codes, and that nothing is left behind."""
import json, os, shutil, signal, subprocess, sys, tempfile, time, unittest
os.environ["LEAN_DEV_FLOW_LOG"] = "off"   # the hooks run by these tests do not count as real use

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills", "lean-dev-flow", "templates", "scripts", "mutate.py")
ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
TEST = "%s t.py" % sys.executable


class Mutate(unittest.TestCase):
    def setUp(self):
        self.top = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.top, True)
        self.app, self.tmp = self.top + "/app", self.top + "/tmp"
        os.mkdir(self.app), os.mkdir(self.tmp)
        self.write("m.py", "def add(a, b):\n    return a + b\n\ndef big(a):\n    return a > 10\n")
        self.write("t.py", "import m\nassert m.add(1, 2) == 3\nassert m.big(99)\n")
        self.sh("git init -q && git add . && git commit -qm x")

    def write(self, name, text):
        with open(os.path.join(self.app, name), "w") as f:
            f.write(text)

    def sh(self, cmd):
        return subprocess.run(cmd, shell=True, cwd=self.app, env=ENV, check=True, capture_output=True, text=True).stdout

    def items(self, *pairs, test=TEST):
        path = self.top + "/list.json"
        with open(path, "w") as f:
            json.dump([{"file": "m.py", "old": o, "new": n, "test": test} for o, n in pairs], f)
        return [sys.executable, SCRIPT, path]

    def mutate(self, want, *pairs, args=(), **kw):
        r = subprocess.run([*self.items(*pairs, **kw), *args], cwd=self.app, env={**ENV, "TMPDIR": self.tmp}, capture_output=True, text=True)
        self.assertEqual(r.returncode, want, r.stdout + r.stderr)
        self.clean()
        return r.stdout

    def clean(self):
        self.assertEqual(self.sh("git status --porcelain"), "")
        self.assertEqual(len(self.sh("git worktree list").splitlines()), 1)
        self.assertEqual(os.listdir(self.tmp), [])

    def test_caught_and_missed(self):
        self.assertIn("m.py: 1 of 1 caught", self.mutate(0, ("a + b", "a - b")))
        out = self.mutate(1, ("a + b", "a - b"), ("a > 10", "a >= 10"))
        self.assertIn("MISSED", out)
        self.assertIn("m.py: 1 of 2 caught", out)

    def test_the_failure_is_named(self):
        self.assertRegex(self.mutate(0, ("a + b", "a - b")), r"(?m)^caught .*\n    AssertionError$")          # the last line, when no line names a test
        out = self.mutate(0, ("a + b", "a - b"), test="python3 t.py || { echo 'ok 1 - x'; printf '\\033[31mnot ok 2 - adds\\033[0m\\nend\\n'; exit 1; }")
        self.assertRegex(out, r"(?m)^caught .*\n    not ok 2 - adds$")
        self.assertIn("    (it printed nothing)", self.mutate(0, ("a + b", "a - b"), test="python3 t.py 2>/dev/null"))
        self.assertRegex(self.mutate(1, ("a > 10", "a >= 10")), r"(?m)^MISSED .*\nm.py: 0 of 1 caught$")

    def test_an_entry_that_does_not_match_is_not_caught(self):
        for old in ("no such text", "return"):   # never, and twice
            out = self.mutate(2, ("a + b", "a - b"), (old, "x"))
            self.assertIn("LIST ERROR", out)
            self.assertIn("1 of 1 caught", out)

    def test_endless_loop_counts_as_caught(self):
        self.assertIn("caught (timeout)", self.mutate(0, ("return a + b", "\n    while True: pass"), args=["--timeout", "2"]))

    def test_broken_before_any_mistake(self):
        self.assertIn("fail without any mistake", self.mutate(2, ("a + b", "a - b"), test="exit 3"))

    def test_an_entry_needs_a_test_command(self):
        self.assertIn('"test"', self.mutate(2, ("a + b", "a - b"), test=""))

    def test_options_that_are_gone_are_an_error(self):
        path = self.items(("a + b", "a - b"), test="touch %s/ran" % self.top)[-1]      # a list that would run
        for args in (("--propose", "m.py"), ("--propose", path), ("--uncovered", path, "--base", "HEAD"), ("--lint", path)):
            r = subprocess.run([sys.executable, SCRIPT, *args], cwd=self.app, env={**ENV, "TMPDIR": self.tmp}, capture_output=True, text=True)
            self.assertEqual((r.returncode, r.stdout), (2, ""), args)
            self.assertIn("unrecognized arguments: " + args[0], r.stderr)
            self.assertFalse(os.path.exists(self.top + "/ran"), args)
            self.clean()

    def test_setup_and_uncommitted_changes(self):
        self.mutate(0, ("a + b", "a - b"), args=["--setup", "touch ready"], test="test -e ready && " + TEST)
        self.assertIn("--setup failed", self.mutate(2, ("a + b", "a - b"), args=["--setup", "false"]))
        self.write("m.py", "changed = 1\n")
        r = subprocess.run(self.items(("a + b", "a - b")), cwd=self.app, env=ENV, capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)
        self.assertIn("not committed", r.stdout)

    def test_at_a_commit_while_the_checkout_changes(self):
        reviewed = self.sh("git rev-parse HEAD").strip()
        self.write("m.py", "committed = 1\n")
        self.sh("git commit -qam later")
        self.write("m.py", "half = 1\n")              # the author is in the middle of the next change
        def go(*args, want):
            r = subprocess.run([*self.items(("a + b", "a - b")), *args], cwd=self.app, env={**ENV, "TMPDIR": self.tmp}, capture_output=True, text=True)
            self.assertEqual(r.returncode, want, r.stdout + r.stderr)
            return r.stdout + r.stderr
        self.assertIn("1 of 1 caught", go("--at", reviewed, want=0))
        self.assertIn("not committed", go(want=2))
        self.assertIn("no such commit", go("--at", "nothing", want=2))
        with open(os.path.join(self.app, "m.py")) as f:
            self.assertEqual(f.read(), "half = 1\n")
        self.sh("git checkout -q m.py")
        self.clean()

    def test_interrupted(self):
        for sig in (signal.SIGTERM, signal.SIGINT):
            started = self.top + "/started"
            p = subprocess.Popen(self.items(("a + b", "a - b"), test="touch %s; sleep 60" % started), cwd=self.app,
                                 env={**ENV, "TMPDIR": self.tmp}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            end = time.monotonic() + 20
            while not os.path.exists(started):
                self.assertLess(time.monotonic(), end)
                time.sleep(0.05)
            p.send_signal(sig)
            self.assertNotEqual(p.wait(20), 0)
            self.clean()
            os.remove(started)


if __name__ == "__main__":
    unittest.main()
