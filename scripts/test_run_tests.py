#!/usr/bin/env python3
# reads: scripts/run_tests.py
"""python3 test_run_tests.py: run_tests.py leaves no test out, and says when it did."""
import json, os, subprocess, sys, tempfile, time, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
HEAD = "import os, unittest\nclass A(%s):\n"
TEST = "    def test_%d(self): open(os.environ['SEEN'], 'a').write('%d ')\n"
MAIN = "if __name__ == '__main__': unittest.main()\n"


class Run(unittest.TestCase):
    def run_on(self, *texts):
        """exit code, output, the tests that ran"""
        with tempfile.TemporaryDirectory() as d:
            for i, text in enumerate(texts):
                with open("%s/test_%d.py" % (d, i), "w") as f:
                    f.write(text)
            open(d + "/seen", "w").close()
            r = subprocess.run([sys.executable, HERE + "/run_tests.py"] + ["%s/test_%d.py" % (d, i) for i in range(len(texts))],
                               capture_output=True, text=True, env={**os.environ, "SEEN": d + "/seen"})
            with open(d + "/seen") as f:
                return r.returncode, r.stdout + r.stderr, sorted(map(int, f.read().split()))

    def test_every_test_runs_once(self):
        many = "".join(TEST % (n, n) for n in range(45))
        code, out, seen = self.run_on(HEAD % "unittest.TestCase" + many + MAIN, HEAD % "unittest.TestCase" + TEST % (99, 99) + MAIN)
        self.assertEqual((code, seen), (0, [*range(45), 99]), out)
        self.assertIn("46 tests in 2 files", out)
        base = "import os, unittest\nclass B(unittest.TestCase):\n" + TEST % (77, 77) + "class A(B):\n" + many
        code, out, seen = self.run_on(base + MAIN)                               # test_77 runs in A too: only unittest knows
        self.assertEqual((code, seen), (0, [*range(45), 77, 77]), out)

    def test_tests_that_the_text_does_not_show_run_too(self):
        many = HEAD % "unittest.TestCase" + "".join(TEST % (n, n) for n in range(25))
        for more in ("class C(A):\n    def setUp(self): self.fail('hidden')\n",
                     "class C(unittest.IsolatedAsyncioTestCase):\n    async def test_a(self): self.fail('hidden')\n",
                     "setattr(A, 'test_made', lambda self: self.fail('hidden'))\n",
                     "    def bad(self): self.fail('hidden')\n    test_alias = bad\n",
                     "    if True:\n        def test_if(self): self.fail('hidden')\n",
                     "setattr(A, 'test made up', lambda self: self.fail('hidden'))\n",
                     "B = A\nclass A(unittest.TestCase):\n    def test_1(self): self.fail('hidden')\n",
                     "B = A\nclass A(unittest.TestCase):\n    def test_new(self): self.fail('hidden')\n",
                     "print('no end of line', end='')\nclass C(unittest.TestCase):\n    def test_new(self): self.fail('hidden')\n",
                     "class C:\n    class D(unittest.TestCase):\n        def test_new(self): self.fail('hidden')\nE = C.D\n",
                     "class C(unittest.TestCase):\n    def __init__(self, n='runTest', x=0): super().__init__(n)\n    def other(self): self.fail('hidden')\n"
                     "def load_tests(loader, tests, pattern):\n    tests.addTest(C('other', 1))\n    return tests\n"):
            code, out, _ = self.run_on(many + more + MAIN)
            self.assertEqual(code, 1, more + out)
            self.assertIn("hidden", out)

    def test_what_only_a_run_of_the_file_adds_runs_too(self):
        many = HEAD % "unittest.TestCase" + "".join(TEST % (n, n) for n in range(25))
        for main in ("if __name__ == '__main__':\n    A.test_late = lambda self: self.fail('hidden')\n    unittest.main()\n",
                     "if __name__ == '__main__':\n    A.test_late = lambda self: self.fail('hidden')\n" + MAIN):
            code, out, _ = self.run_on(many + main)
            self.assertEqual((code, "hidden" in out), (1, True), main + out)

    def test_a_file_that_starts_itself_again_is_split_too(self):
        again = "import os, sys\nif not os.environ.get('AGAIN'):\n    os.environ['AGAIN'] = '1'\n    os.execv(sys.executable, [sys.executable, *sys.argv])\n"
        code, out, seen = self.run_on(again + HEAD % "unittest.TestCase" + "".join(TEST % (n, n) for n in range(30)) + MAIN)
        self.assertEqual((code, seen), (0, list(range(30))), out)

    def test_what_fails_or_does_not_run_is_said(self):
        many = HEAD % "unittest.TestCase" + "".join(TEST % (n, n) for n in range(30))
        code, out, _ = self.run_on(many + "    def test_bad(self): self.fail('this one')\n" + MAIN)
        self.assertEqual(code, 1)
        self.assertIn("this one", out)
        for text in (many, "import nowhere\n", MAIN.replace("unittest.main()", "pass"),
                     "import sys\nsys.argv[2:] = []\n" + many + MAIN):      # each group says OK, but ran one of its tests
            code, out, _ = self.run_on(text)
            self.assertEqual(code, 1, text[-80:] + out)

    def test_what_did_not_change_is_not_run_again(self):
        with tempfile.TemporaryDirectory() as d:
            def put(path, text):
                os.makedirs(os.path.dirname(d + "/" + path), exist_ok=True)
                with open(d + "/" + path, "w") as f:
                    f.write(text)
            files = {1: "plugins/a/tests/test_a.py", 2: "plugins/b/hooks/test_b.py", 3: "scripts/test_c.py"}
            def ran(*args, code=0):
                open(d + "-seen", "w").close()
                r = subprocess.run([sys.executable, HERE + "/run_tests.py", *args, *files.values()], cwd=d, capture_output=True, text=True,
                                   env={**os.environ, "SEEN": d + "-seen"})
                self.assertEqual(r.returncode, code, r.stdout + r.stderr)
                with open(d + "-seen") as f:
                    return sorted(map(int, f.read().split())), r.stdout
            self.addCleanup(lambda: os.remove(d + "-seen"))
            subprocess.run(["git", "init", "-q", d], check=True)
            put(".gitignore", "*.pyc\nignored\n")
            for n, path in files.items():
                put(path, HEAD % "unittest.TestCase" + TEST % (n, n) + MAIN)
            self.assertEqual(ran()[0], [1, 2, 3])
            seen, out = ran()
            self.assertEqual(seen, [])
            self.assertIn("3 files passed within a day", out)
            self.assertEqual(ran("--all")[0], [1, 2, 3])
            put("plugins/a/skills/x.md", "new, not even added to git")
            seen, out = ran()
            self.assertEqual(seen, [1, 3])                          # not plugin b; a test outside the plugins may read everything
            self.assertIn("2 tests in 2 files", out)
            self.assertIn("1 files passed", out)
            os.chmod(d + "/plugins/b/hooks/test_b.py", 0o755)
            self.assertEqual(ran()[0], [2, 3])
            put("plugins/a/ignored", "x")
            self.assertEqual(ran()[0], [])
            os.remove(d + "/plugins/a/skills/x.md")                 # as it was at first: that passed
            os.chmod(d + "/plugins/b/hooks/test_b.py", 0o644)
            self.assertEqual(ran()[0], [])

            put("plugins/b/bad", "")                                # a failure is never kept
            good = HEAD % "unittest.TestCase" + TEST % (2, 2)
            put(files[2], good + "    def test_x(self): self.assertFalse(os.path.exists('plugins/b/bad'))\n" + MAIN)
            self.assertEqual([ran(code=1)[0], ran(code=1)[0]], [[2, 3], [2]])
            os.remove(d + "/plugins/b/bad")
            self.assertEqual([ran()[0], ran()[0]], [[2, 3], []])
            put(files[2], good + "    def test_y(self): open('plugins/b/made', 'a').write('x')\n" + MAIN)
            self.assertIn(2, ran()[0])                              # what it read changed while it ran: not kept
            self.assertIn(2, ran()[0])

            put(files[2], good + MAIN)
            ran()
            kept = d + "/.git/tests-passed.json"
            for age, runs in ((23 * 3600, []), (25 * 3600, [1, 2, 3]), (-60, [1, 2, 3])):
                with open(kept) as f:
                    old = dict.fromkeys(json.load(f), time.time() - age)
                with open(kept, "w") as f:
                    json.dump(old, f)
                self.assertEqual(ran()[0], runs, age)
            for text in ("", "[]", '{"a": "b"}'):
                with open(kept, "w") as f:
                    f.write(text)
                self.assertEqual(ran()[0], [1, 2, 3], text)

    def test_a_file_sees_only_what_it_says_it_reads(self):
        with tempfile.TemporaryDirectory() as d:
            def put(path, text):
                os.makedirs(os.path.dirname(d + "/" + path), exist_ok=True)
                with open(d + "/" + path, "w") as f:
                    f.write(text)
            def ran(code=0):
                r = subprocess.run([sys.executable, HERE + "/run_tests.py", d + "/plugins/a/tests/test_a.py"], capture_output=True, text=True)
                self.assertEqual(r.returncode, code, r.stdout + r.stderr)
                return "not run again" not in r.stdout, r.stdout + r.stderr
            subprocess.run(["git", "init", "-q", d], check=True)
            for name in ("said/one", "said/sub/two", "saidnot", "other"):
                put("plugins/a/" + name, "1")
            put("other", "1")
            os.chmod(d + "/plugins/a/said/one", 0o755)
            os.symlink("one", d + "/plugins/a/said/link")
            test = """import os, unittest
class A(unittest.TestCase):
    def test_1(self):
        here = os.path.dirname(os.path.abspath(__file__)) + "/.."
        found = sorted(os.path.relpath(os.path.join(at, f), here) for at, _, files in os.walk(here + "/../..") for f in files if not f.endswith(".pyc"))
        self.assertEqual(found, ["said/link", "said/one", "said/sub/two", "tests/test_a.py"])
        self.assertTrue(os.access(here + "/said/one", os.X_OK) and os.path.islink(here + "/said/link"))
""" + MAIN
            for waits in ("", "# waits\n"):
                put("plugins/a/tests/test_a.py", "#!/usr/bin/env python3\n# reads: said\n" + waits + test)
                self.assertEqual([ran()[0], ran()[0]], [True, False])
                for name, again in (("plugins/a/other", False), ("plugins/a/saidnot", False), ("other", False), ("plugins/a/said/sub/two", True), ("plugins/a/said/one", True)):
                    put(name, waits + name)
                    self.assertEqual(ran()[0], again, name)
            put("plugins/a/tests/test_a.py", "# reads: said nowhere\n" + test)
            self.assertIn("nothing at plugins/a/nowhere", ran(1)[1])
            put("plugins/a/tests/test_a.py", test)                  # without the line it runs where it is, and sees everything
            self.assertIn(".git/HEAD", ran(1)[1])
            self.assertIn("plugins/a/tests/test_a.py: exit code 1", ran(1)[1])


if __name__ == "__main__":
    unittest.main()
