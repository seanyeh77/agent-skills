#!/usr/bin/env python3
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

    def test_an_entry_that_does_not_match_is_not_caught(self):
        for old in ("no such text", "return"):   # never, and twice
            out = self.mutate(2, ("a + b", "a - b"), (old, "x"))
            self.assertIn("LIST ERROR", out)
            self.assertIn("1 of 1 caught", out)

    def test_endless_loop_counts_as_caught(self):
        self.assertIn("caught (timeout)", self.mutate(0, ("return a + b", "\n    while True: pass"), args=["--timeout", "2"]))

    def test_broken_before_any_mistake(self):
        self.assertIn("fail without any mistake", self.mutate(2, ("a + b", "a - b"), test="exit 3"))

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


class Propose(unittest.TestCase):
    """--propose and --uncovered read only the lines changed since the base."""
    OLD = "export function fee(a: number) {\n  return a + 1;\n}\n"
    NEW = ("export function fee(a: number) {\n  if (a < 0) throw new Error('neg');\n  if (a >= 100) return 0;\n"
           "  const b = a.limit ?? 10;\n  return a > 5 || b === 3 ? a : b;\n}\n\n"
           "export const order = (xs: number[]) => {\n  return xs.sort((x, y) => x - y);\n};\n\n"
           "export async function rows(db) {\n  return db.q('select nullif(t.n, 0) from t inner join u on u.id = t.u');\n}\n\n"
           "export function untouched() {\n  return 1;\n}\n")

    def setUp(self):
        self.top = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.top, True)
        self.app = self.top + "/app"
        os.makedirs(self.app + "/src")
        self.write("src/fee.ts", self.OLD + "\nexport function untouched() {\n  return 1;\n}\n")
        self.write("src/fee.test.ts", "test\n")
        self.write("src/other.py", "def keep(a):\n    return a\n")
        self.sh("git init -q -b main && git add . && git commit -qm base && git checkout -qb work")
        self.write("src/fee.ts", self.NEW)
        self.write("src/other.py", "def keep(a):\n    return a\n\ndef new(a):\n    if a <= 1:\n        return 0\n    return a\n")
        self.sh("git commit -qam work")

    def write(self, name, text):
        with open(os.path.join(self.app, name), "w") as f:
            f.write(text)

    def read(self, name):
        with open(os.path.join(self.app, name)) as f:
            return f.read()

    def sh(self, cmd):
        return subprocess.run(cmd, shell=True, cwd=self.app, env=ENV, check=True, capture_output=True, text=True).stdout

    def run_(self, *args, want=0):
        r = subprocess.run([sys.executable, SCRIPT, *args], cwd=self.app, env=ENV, capture_output=True, text=True)
        self.assertEqual(r.returncode, want, r.stdout + r.stderr)
        return r

    def propose(self, *args):
        r = self.run_("--propose", *args)
        return json.loads(r.stdout), r.stderr

    def test_candidates_of_every_kind_and_only_on_changed_lines(self):
        items, err = self.propose("src/fee.ts", "--max-per-file", "99")
        text = self.read("src/fee.ts")
        for i in items:
            self.assertEqual(set(i), {"file", "old", "new", "test"})
            self.assertEqual(text.count(i["old"]), 1, i)
            self.assertNotEqual(i["old"], i["new"])
        after = [text.replace(i["old"], i["new"]) for i in items]
        for want in ("a <= 0", "a > 100", "10 ?? a.limit", "b !== 3", "a > 5 && b", "a >= 5",
                     ".sort((y, x) =>", "select t.n from", "left join", "a >= 101", "a.limit ?? 11"):
            self.assertTrue(any(want in t for t in after), want)
        self.assertTrue(any("throw new Error" not in t for t in after))           # the guard is gone
        self.assertTrue(any("return 0;" not in t for t in after))
        self.assertFalse(any("return 2;" in t for t in after))                    # untouched() did not change
        self.assertEqual({i["test"] for i in items}, {i["test"] for i in items if "src/fee.test.ts" in i["test"]})

    def test_at_most_n_per_file_and_unknown_tests(self):
        items, err = self.propose("src/fee.ts", "src/other.py")
        self.assertEqual(len([i for i in items if i["file"] == "src/fee.ts"]), 8)
        self.assertEqual(len({i["old"] + i["new"] for i in items if i["file"] == "src/fee.ts"}), 8)
        py = [i for i in items if i["file"] == "src/other.py"]
        self.assertTrue(any("a < 1" in i["new"] for i in py), py)
        self.assertEqual({i["test"] for i in py}, {""})
        self.assertIn("src/other.py", err)
        self.assertNotIn("def keep", " ".join(i["old"] for i in py))

    def test_an_old_that_occurs_twice_gets_more_context(self):
        self.write("src/fee.ts", self.NEW + "export function twin(a: number) {\n  if (a < 0) throw new Error('neg');\n  return a;\n}\n")
        self.sh("git commit -qam twin")
        items, _ = self.propose("src/fee.ts", "--max-per-file", "99")
        text = self.read("src/fee.ts")
        olds = [i["old"] for i in items if "a < 0" in i["old"]]
        self.assertTrue(olds)
        for o in olds:
            self.assertEqual(text.count(o), 1, o)

    def test_base(self):
        self.assertEqual(self.propose("src/fee.ts", "--base", "HEAD")[0], [])
        self.write("src/other.py", "def keep(a):\n    return a < 2\n")
        self.assertTrue(any(i["file"] == "src/other.py" for i in self.propose("src/other.py", "--base", "HEAD")[0]))

    def test_uncovered(self):
        path = self.top + "/list.json"
        with open(path, "w") as f:
            json.dump([{"file": "src/fee.ts", "old": "x - y", "new": "y - x", "test": "t"}], f)
        out = self.run_("--uncovered", path, want=1).stdout
        for name in ("fee", "rows", "new"):
            self.assertRegex(out, r"(?m)^src/\S+:\d+ %s$" % name)
        for name in ("order", "untouched", "keep"):
            self.assertNotRegex(out, r"(?m) %s$" % name)
        with open(path, "w") as f:
            json.dump([{"file": "src/fee.ts", "old": o, "new": "x", "test": "t"} for o in ("x - y", "a >= 100", "inner join")]
                      + [{"file": "src/other.py", "old": "a <= 1", "new": "a < 1", "test": "t"}], f)
        self.assertEqual(self.run_("--uncovered", path).stdout, "")

    def test_test_command_follows_the_lock_file(self):
        self.write("package.json", '{"devDependencies": {"vitest": "1"}}')
        self.sh("git add . && git commit -qm pkg")
        for lock, want in ((None, "npx vitest run "), ("pnpm-lock.yaml", "pnpm exec vitest run "),
                           ("yarn.lock", "yarn vitest run "), ("bun.lockb", "bunx vitest run ")):
            if lock:
                self.write(lock, "")
            items, _ = self.propose("src/fee.ts")
            self.assertEqual({i["test"] for i in items}, {want + "src/fee.test.ts"}, lock)
            if lock:
                os.remove(os.path.join(self.app, lock))

    def test_comments_are_skipped(self):
        self.write("src/fee.ts", self.NEW + "// Task 31 runs when a < b\n/* 5 > 3 */\n * note 2 > 1\n"
                   "export const keep = (a: number) => a < 4; // 7 > 3 and 'x' // y\n"
                   "export const url = (a: number) => a > 'http://x' ? 9 : 2;\n")
        self.write("src/other.py", "def keep(a):\n    # 6 > 5\n    return a > 1  # 8 > 2\n")
        self.sh("git commit -qam comments")
        items, _ = self.propose("src/fee.ts", "src/other.py", "--max-per-file", "999")
        text = {f: self.read(f) for f in ("src/fee.ts", "src/other.py")}
        after = [text[i["file"]].replace(i["old"], i["new"]) for i in items]
        for gone in ("Task 3", "a < b\n", "5 > 3 ", "2 > 1", "7 > 3 and", "6 > 5", "8 > 2"):
            self.assertTrue(all(gone in t for t, i in zip(after, items) if gone in text[i["file"]]), gone)
        for want in ("a <= 4;", "a > 0", "? 10 : 2"):
            self.assertTrue(any(want in t for t in after), want)

    def test_lint(self):
        good, bad = self.top + "/good.json", self.top + "/bad.json"
        with open(good, "w") as f:
            json.dump([{"file": "src/fee.ts", "old": "x - y", "new": "y - x", "test": "t"}], f)
        with open(bad, "w") as f:
            json.dump([{"file": "src/fee.ts", "old": "inner join", "new": "left join", "test": "t"},
                       {"file": "src/fee.ts", "old": "return", "new": "x", "test": "t"},
                       {"file": "src/gone.ts", "old": "a", "new": "b", "test": "t"},
                       {"file": "src/fee.ts", "old": "a >= 100", "new": "a >= 100", "test": "t"}], f)
        self.assertIn("4 entries", self.run_("--lint", good, good, good, good).stdout)
        out = self.run_("--lint", good, bad, want=2).stdout
        self.assertNotIn("inner join", out)
        self.assertNotIn("x - y", out)
        self.assertRegex(out, r"bad.json:2 src/fee.ts: .*occurs \d+ times")
        self.assertRegex(out, r"bad.json:3 src/gone.ts: no such file")
        self.assertRegex(out, r"bad.json:4 .*same")
        with open(bad, "w") as f:
            f.write("{")
        self.assertIn("bad.json", self.run_("--lint", bad, want=2).stdout)

    def test_uncovered_takes_several_lists_and_skips_tests(self):
        self.write("src/fee.test.ts", "export function helper() {\n  return 1 < 2;\n}\n")
        self.write("src/types.d.ts", "export function decl(a: number): void;\n")
        os.makedirs(self.app + "/test/helpers")
        self.write("test/helpers/make.ts", "export function make() {\n  return 1 < 2;\n}\n")
        self.sh("git add . && git commit -qm tests")
        one, two = self.top + "/one.json", self.top + "/two.json"
        with open(one, "w") as f:
            json.dump([{"file": "src/fee.ts", "old": o, "new": "x", "test": "t"} for o in ("x - y", "a >= 100")], f)
        with open(two, "w") as f:
            json.dump([{"file": "src/fee.ts", "old": "inner join", "new": "x", "test": "t"},
                       {"file": "src/other.py", "old": "a <= 1", "new": "a < 1", "test": "t"}], f)
        self.assertEqual(self.run_("--uncovered", one, two).stdout, "")
        out = self.run_("--uncovered", one, want=1).stdout
        self.assertRegex(out, r"(?m) rows$")
        for name in ("helper", "decl", "make"):
            self.assertNotRegex(out, r"(?m) %s$" % name)

    def test_a_base_that_does_not_exist(self):
        path = self.top + "/list.json"
        with open(path, "w") as f:
            json.dump([{"file": "src/fee.ts", "old": "x - y", "new": "y - x", "test": "t"}], f)
        for args in (("--uncovered", path), ("--propose", "src/fee.ts")):
            r = self.run_(*args, "--base", "no-such-commit", want=2)
            self.assertNotIn("Traceback", r.stdout + r.stderr)
            self.assertIn("no-such-commit", r.stdout)
            self.assertIn("git log --oneline", r.stdout)
            self.assertEqual(len(r.stdout.strip().splitlines()), 1, r.stdout)

    def test_the_old_usage_needs_a_test_command(self):
        path = self.top + "/list.json"
        with open(path, "w") as f:
            json.dump([{"file": "src/fee.ts", "old": "x - y", "new": "y - x", "test": ""}], f)
        self.assertIn('"test"', self.run_(path, want=2).stdout)


if __name__ == "__main__":
    unittest.main()
