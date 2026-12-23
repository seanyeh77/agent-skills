#!/usr/bin/env python3
"""python3 test_run_tests.py: run_tests.py leaves no test out, and says when it did."""
import os, subprocess, sys, tempfile, unittest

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
                     "    if True:\n        def test_if(self): self.fail('hidden')\n"):
            code, out, _ = self.run_on(many + more + MAIN)
            self.assertEqual(code, 1, more + out)
            self.assertIn("hidden", out)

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
                     many + "if __name__ == '__main__': unittest.main(argv=['x', 'A.test_1'])\n"):      # says OK, but ran one
            code, out, _ = self.run_on(text)
            self.assertEqual(code, 1, text[-80:] + out)


if __name__ == "__main__":
    unittest.main()
