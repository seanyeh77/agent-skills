"""The demos of both templates leave the terminal as it was, and check_terminal.py notices when one does not."""
import importlib.util, os, shutil, subprocess, sys, tempfile, time, unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SKILL = Path(__file__).parents[1] / "skills/bash-terminal-progress-ui"
CHECK = SKILL / "scripts/check_terminal.py"
MENU = "Where to install?"
RUN = {"ui.sh": "bash", "ui.py": sys.executable}


@unittest.skipUnless(shutil.which("dash"), "dash is not installed")
class Terminal(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)

    def command(self, name, *changes):
        text = (SKILL / "templates" / name).read_text()
        for old, new in changes:
            self.assertIn(old, text)
            text = text.replace(old, new)
        file = self.tmp / name
        file.write_text(text)
        return ["env", f"HOME={self.tmp}", "XDG_STATE_HOME=", RUN[name], str(file), "demo"]

    def program(self, name, body):
        """a program that uses a template"""
        shutil.copy(SKILL / "templates" / name, self.tmp / name)
        file = self.tmp / ("prog-" + name)
        file.write_text({"ui.sh": f'set -euo pipefail\n. "{self.tmp}/ui.sh"\nui_start prog test\n', "ui.py": "import sys\nfrom ui import UI\nui = UI('prog', 'test')\n"}[name] + body)
        return ["env", f"HOME={self.tmp}", "XDG_STATE_HOME=", RUN[name], str(file)]

    def terminal(self, command, cols=60, rows=12):
        spec = importlib.util.spec_from_file_location("check_terminal", CHECK)
        ct = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(ct)
        s = ct.Session(" ".join(command), cols, rows)
        self.addCleanup(s.close)
        return s

    def check(self, command, cols=80, text=MENU, options=()):
        r = subprocess.run([sys.executable, str(CHECK), *options, "--text", text, "--cols", str(cols), "--", *command], capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr

    def test_templates_pass(self):
        commands = {n: self.command(n) for n in RUN}
        with ThreadPoolExecutor(2) as pool:
            for name, (code, out) in zip(commands, pool.map(lambda c: self.check(c, 40), commands.values())):
                self.assertEqual(code, 0, name + "\n" + out)

    def test_broken_programs_are_noticed(self):
        broken = {
            "sh: Ctrl+Z works in the menu": (self.command("ui.sh", ("time 0 susp undef", "time 0")), ["Ctrl+Z", "bg,"]),
            "py: nothing is restored before it stops": (self.command("ui.py", ("        def pause(*_):\n            off()\n", "        def pause(*_):\n")), ["Ctrl+Z", "bg,"]),
        }
        with ThreadPoolExecutor(2) as pool:
            for name, (code, out) in zip(broken, pool.map(lambda c: self.check(c[0]), broken.values())):
                self.assertEqual(code, 1, name + "\n" + out)
                bad = [line.split()[0] for line in out.splitlines() if not line.endswith(" ok")]
                self.assertEqual(bad, broken[name][1], out)

    def test_reading_in_the_background_is_noticed(self):
        code, out = self.check(self.command("ui.py", ("            if not self._foreground() and os.isatty(fd):   #", "            if False:   #"), ("[0] and (self._foreground() or not os.isatty(fd))", "[0]")))
        self.assertEqual(code, 1, out)
        self.assertRegex(out, "bg, fg +after fg")

    def test_a_password_lock_is_noticed(self):
        code, out = self.check(self.command("ui.sh", ("-echo -icanon min 1 time 0 susp", "-echo susp")))
        self.assertEqual(code, 1, out)
        self.assertRegex(out, "Down +looks like a password")

    def test_a_missing_signal_handler_is_noticed(self):
        code, out = self.check(self.command("ui.py", ('("SIGTERM", "SIGQUIT", "SIGHUP")', "()")))
        self.assertEqual(code, 1, out)
        self.assertRegex(out, r"SIGTERM +typing is not shown")

    def test_text_that_never_appears_is_no_pass(self):
        self.assertEqual(self.check(["true"])[0], 2)

    def test_the_whole_demo(self):
        for name in RUN:
            with self.subTest(name):
                s = self.terminal(self.command(name))
                for text, keys in ((MENU, "\033[B\n"), ("q quit", " \n"), ("Folder", "\n"), ("Use colours?", "y"), ("Install?", "y\n"), ("Next", "")):
                    self.assertTrue(s.until(text), f"{name}: {text}\n{s.raw}")
                    s.rest(0.2)
                    s.type(keys)
                self.assertEqual(s.wrong(), [])
                self.assertIn("中文名稱", s.raw.split("Folder")[0].split(MENU)[-1])   # the row that cannot be chosen was skipped
                self.assertIn("A step that fails", s.raw)
                self.assertNotIn("\033[2J", s.raw)

    STEPS = {"ui.sh": """job a "Step A" sh -c 'sleep 47.1; :'; job b "Step B" sleep 47.2; jobs_wait\n""",
             "ui.py": """ui.steps(("Step A", ["sh", "-c", "sleep 47.1; :"]), ("Step B", ["sleep", "47.2"]))\n"""}

    def test_leaving_while_steps_run(self):
        for name in RUN:
            with self.subTest(name):
                code, out = self.check(self.program(name, self.STEPS[name]), text="Step A", options=["--running"])
                self.assertEqual(code, 0, out)

    def test_a_program_left_running_is_noticed(self):
        code, out = self.check(["sh", "-c", "sleep 48.1 & exec " + " ".join(self.command("ui.sh"))])
        self.assertEqual(code, 1, out)
        self.assertRegex(out, "q +still running: sleep 48.1")

    def test_without_ps(self):
        """small images have none"""
        bin = self.tmp / "bin"
        bin.mkdir()
        for tool in ("bash", "sh", "cat", "sed", "awk", "stty", "mktemp", "mkdir", "rm", "mv", "sleep", "tail", "tr", "env"):
            (bin / tool).symlink_to(shutil.which(tool))
        for name in RUN:
            with self.subTest(name):
                command = self.program(name, self.STEPS[name])
                code, out = self.check([command[0], f"PATH={bin}", *command[1:-2], shutil.which(command[-2]), command[-1]], text="Step A", options=["--running"])
                self.assertEqual(code, 0, out)

    def test_ignored_signals_of_the_caller(self):
        command = [sys.executable, str(CHECK), "--running", "--text", "Step A", "--", *self.program("ui.sh", self.STEPS["ui.sh"])]
        r = subprocess.run(["bash", "-c", "trap '' HUP INT; exec \"$@\"", "x", *command], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_steps_are_drawn_without_stdin(self):
        s = self.terminal([*self.program("ui.py", self.STEPS["ui.py"]), "</dev/null"])
        self.assertTrue(s.until("Step A", 5), s.raw)
        s.type("\003")

    def test_lines_inside_a_step(self):
        s = self.terminal(self.program("ui.sh", "f() { warn careful; run inner true; echo last; sleep 0.5; }\nrun Step f; row END\n"))
        self.assertTrue(s.until("END"), s.raw)
        self.assertNotIn("\033[33m!", s.raw)
        self.assertIn("!! careful", (self.tmp / ".local/state/prog/run.log").read_text())

    def test_a_step_that_is_over_too_soon(self):
        self.assertEqual(self.check(["echo", "Short"], text="Short", options=["--running"])[0], 2)

    def test_an_early_or_pasted_yes_does_not_count(self):
        bodies = {"ui.sh": "sleep 1; if ask_sure Sure?; then row STARTED; else row refused; fi\n",
                  "ui.py": "import time; time.sleep(1); ui.row('STARTED' if ui.sure('Sure?') else 'refused')\n"}
        for name in RUN:
            with self.subTest(name):
                s = self.terminal(self.program(name, bodies[name]))
                self.assertTrue(s.until("test"))
                s.type("y\n")
                self.assertTrue(s.until("Sure?"))
                s.type("echo y\ny\n")
                self.assertTrue(s.until("refused"), s.raw)
                self.assertNotIn("STARTED", s.raw)

    def test_more_steps_than_rows(self):
        go = self.tmp / "go"   # the steps end when the test says so, however slow the machine is
        step = self.tmp / "step"
        step.write_text(f"while [ ! -e {go} ]; do sleep 0.1; done\n")
        bodies = {"ui.sh": f'for i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do job j$i "Step-$i-" sh {step}; done; jobs_wait; row END\n',
                  "ui.py": f"ui.steps(*[(f'Step-{{i}}-', ['sh', '{step}']) for i in range(1, 16)], at_once=8); ui.row('END')\n"}
        for name in RUN:
            with self.subTest(name):
                s = self.terminal(self.program(name, bodies[name]))
                go.unlink(missing_ok=True)
                end = time.monotonic() + 60
                while s.raw.count("\033[J") < 6:
                    self.assertLess(time.monotonic(), end, s.raw)
                    s.read(0.1)
                go.touch()
                self.assertTrue(s.until("END", 60), s.raw)
                frames = s.raw.split("\033[J")
                for frame in frames[:-2]:   # the last draw shows all and is not drawn over
                    self.assertLessEqual(frame.count("\n"), 14, frame)
                    self.assertLessEqual(frame.count("Step-"), 9)
                self.assertEqual(frames[-2].count("Step-"), 15)

    def test_failed_steps_in_bash(self):
        for serial in "01":
            body = "job a A false; job b B sh -c 'echo ran B'; rc=0; jobs_wait || rc=$?; echo rc=$rc; jobs_wait; echo reset; run C true; run D false || echo D failed\n"
            r = subprocess.run(["env", "SERIAL=" + serial, *self.program("ui.sh", body)], capture_output=True, text=True, stdin=subprocess.DEVNULL, start_new_session=True)
            for text in ("ran B", "rc=1", "reset", "D failed"):
                self.assertIn(text, r.stdout, serial + r.stderr)

    def test_a_function_that_fails_in_the_middle(self):
        f = "f() { false; echo went on; }\n"
        for body, code, text in ((f + "job x X f; jobs_wait || echo noticed\n", 0, "noticed"), (f + "run X f\n", 1, "failed"), (f + "run X f || true\n", 1, "is a function")):
            r = subprocess.run(self.program("ui.sh", body), capture_output=True, text=True, stdin=subprocess.DEVNULL, start_new_session=True)
            self.assertEqual(r.returncode, code, body + r.stdout + r.stderr)
            self.assertIn(text, r.stdout + r.stderr)
            self.assertNotIn("went on", r.stdout)

    def test_the_log_after_ctrl_c(self):
        for name, body in {"ui.sh": """job a "Step A" sh -c 'echo reason; sleep 49'; jobs_wait\n""", "ui.py": """ui.steps(("Step A", ["sh", "-c", "echo reason; sleep 49"]))\n"""}.items():
            with self.subTest(name):
                s = self.terminal(self.program(name, body))
                self.assertTrue(s.until("reason"))
                s.type("\003")
                self.assertTrue(s.until("$ "))
                self.assertIn("reason", (self.tmp / ".local/state/prog/run.log").read_text())

    def test_plain_text_without_a_terminal(self):
        for name in RUN:
            r = subprocess.run(self.command(name), capture_output=True, text=True, stdin=subprocess.DEVNULL, start_new_session=True, env={**os.environ, "LC_ALL": "C.UTF-8"})
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("==> A step that fails", r.stdout)
            self.assertIn("!! A step that fails failed", r.stderr)


def load_tests(loader, tests, pattern):
    """Runs the tests at the same time: they mostly wait."""
    class AtOnce(unittest.TestSuite):
        def run(self, result, debug=False):
            def one(test):
                own = unittest.TestResult()
                test.run(own)
                return own
            cases = [t for suite in self for t in suite]
            with ThreadPoolExecutor(6) as pool:
                for test, own in zip(cases, pool.map(one, cases)):
                    result.startTest(test)
                    for kind in ("errors", "failures"):
                        getattr(result, kind).extend(getattr(own, kind))
                    result.skipped.extend(own.skipped)
                    if own.wasSuccessful():
                        result.addSuccess(test)
                    result.stopTest(test)
            return result
    return AtOnce(tests)


if __name__ == "__main__":
    unittest.main()
