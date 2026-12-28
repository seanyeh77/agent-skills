"""The demos of both templates leave the terminal as it was, and check_terminal.py notices when one does not."""
import faulthandler, importlib.util, os, re, shutil, signal, subprocess, sys, tempfile, time, unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SKILL = Path(__file__).parents[1] / "skills/bash-terminal-progress-ui"
CHECK = SKILL / "scripts/check_terminal.py"
MENU = "Where to install?"
RUN = {"ui.sh": "bash", "ui.py": sys.executable}


class Files(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)

    def test_copies_of_the_template(self):
        """after a change of a template: add a line "VERSION FILE HASH" to templates/versions, with the new version of the plugin"""
        def copy(text):
            (self.tmp / "copy").write_text(text)
            r = subprocess.run([sys.executable, str(CHECK), "--copy", str(self.tmp / "copy")], capture_output=True, text=True)
            return r.returncode, r.stdout
        for name in RUN:
            text = (SKILL / "templates" / name).read_text()
            code, out = copy("#!/bin/sh\nmine\n" + text + "\nmore\n")
            self.assertEqual(code, 0, out)
            code, out = copy(text.replace("0.2", "0.3"))
            self.assertEqual(code, 1)
            self.assertIn("changed by hand", out)
            code, out = copy("\n".join(line for line in text.splitlines() if "bash-terminal-progress-ui" not in line))
            self.assertEqual(code, 1)
            self.assertIn("without its marks", out)
        self.assertEqual(copy("no template\n")[0], 2)
        self.assertEqual(copy(text.replace("progress-ui ui.py", "progress-ui ui.zsh"))[0], 1)

    def test_an_old_copy_is_noticed(self):
        skill = self.tmp / "skill"
        shutil.copytree(SKILL, skill)
        with (skill / "templates/versions").open("a") as f:
            f.write("9.9.9 ui.sh 0123456789abcdef\n")
        r = subprocess.run([sys.executable, str(skill / "scripts/check_terminal.py"), "--copy", str(SKILL / "templates/ui.sh")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertRegex(r.stdout, r"ui.sh \d+\.\d+\.\d+: replace it with 9.9.9")

    def test_no_half_characters_without_utf8(self):
        r = subprocess.run(["bash", "-c", '. "$1"; for n in 4 5 6 7 8; do cut_cols "ab中文" $n; echo "$CUT"; done', "x", str(SKILL / "templates/ui.sh")],
                           capture_output=True, env={**os.environ, "LC_ALL": "C"})
        self.assertEqual(r.stdout.decode().split(), ["ab", "ab中", "ab中", "ab中", "ab中文"])
        r = subprocess.run(["bash", "-euc", '. "$1"; cut_cols "" -1', "x", str(SKILL / "templates/ui.sh")], capture_output=True, env={**os.environ, "LC_ALL": "C"})
        self.assertEqual((r.returncode, r.stderr), (0, b""))

    def test_the_screen(self):
        spec = importlib.util.spec_from_file_location("check_terminal", CHECK)
        ct = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(ct)
        menu = "Title\r\none\r\ntwo\r\n"
        for again in ("\033[3A", "\033[3F", "\0338", "\033[u", "\033[H", "\033[1;1H", "\033[2J\033[H", "\033[3A\033[1G\033[J"):
            screen = ct.Screen("\0337\033[s" + menu + (again + menu) * 5, 20, 5)
            self.assertEqual((screen.count("Title"), screen.wrapped, screen.unknown), (1, [], set()), repr(again))
        self.assertEqual(ct.Screen(menu * 3, 20, 5).count("Title"), 3)
        for fits in ("a" * 20 + "\033(B\033[m\r\n", "\033]0;" + "t" * 50 + "\a", "-\b" * 50, "中" * 10, "a" * 10 + "\t" + "b" * 4):
            self.assertEqual(ct.Screen(fits, 20, 5).wrapped, [], repr(fits))
        for wraps in ("a" * 21, "中" * 11, "a" * 19 + "中", "a" * 10 + "\t" + "b" * 8):
            self.assertEqual(len(ct.Screen(wraps, 20, 5).wrapped), 1, repr(wraps))
        self.assertEqual(ct.Screen("\033[2L", 20, 5).unknown, {"L"})
        harmless = ct.Screen("\033[2 q\033[!p\033[38:5:1m\033[?25l\033=\033H", 20, 5)
        self.assertEqual((harmless.unknown, harmless.lines), (set(), [[]]))

    def test_released_versions_stay(self):
        """a line that was published says which version an old copy is: add lines, never change one"""
        name = "templates/versions"
        old = subprocess.run(["git", "show", "origin/main:./" + name], cwd=SKILL, capture_output=True, text=True)
        if old.returncode:
            self.skipTest("nothing published to compare with")
        now = (SKILL / name).read_text().splitlines()
        self.assertEqual(now[:len(old.stdout.splitlines())], old.stdout.splitlines())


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

    def check(self, command, cols=80, text=MENU, options=(), before=()):
        p = subprocess.Popen([*before, sys.executable, "-X", "faulthandler", str(CHECK), *options, "--text", text, "--cols", str(cols), "--", *command],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            out, err = p.communicate(timeout=90)
        except subprocess.TimeoutExpired:
            p.send_signal(signal.SIGABRT)   # faulthandler says where every thread waits
            out, err = p.communicate()
            print("the check hangs\n" + out + err, file=sys.stderr, flush=True)   # now: the report at the end may never come
            self.fail("the check hangs")
        return p.returncode, out + err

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
                bad = [line.split()[0] for line in out.splitlines() if not line.endswith(" ok") and ": template " not in line]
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

    def test_keys_pressed_during_steps_answer_nothing(self):
        bodies = {"ui.sh": "run Step-1 sleep 2\nif ask_yn Sure?; then row YES; else row NO; fi\n",
                  "ui.py": "ui.steps(('Step-1', ['sleep', '2'])); ui.row('YES' if ui.yes('Sure?') else 'NO')\n"}
        bodies = list(bodies.items()) + [("ui.py", "ui.countdown(2, lambda left: 'Step-1'); ui.row('YES' if ui.yes('Sure?') else 'NO')\n")]
        for name, body in bodies:
            with self.subTest(body):
                s = self.terminal(self.program(name, body))
                self.assertTrue(s.until("Step-1"))
                s.type("\ny\n")
                self.assertTrue(s.until("[Y/n]"))
                s.rest(1)
                s.type("n")
                self.assertTrue(s.until("NO", 5), s.raw)
                self.assertNotIn("YES", s.raw)

    def test_keys_pressed_during_steps_do_not_reach_the_shell(self):
        for name in RUN:
            with self.subTest(name):
                s = self.terminal(self.program(name, self.STEPS[name]))
                self.assertTrue(s.until("Step A"))
                s.type("QQ")
                time.sleep(0.5)
                for group in s.children():
                    os.kill(group, signal.SIGTERM)
                self.assertTrue(s.until("$ "))
                s.type("echo do''ne\n")
                self.assertTrue(s.until("done"), s.raw)
                self.assertNotIn("QQ", s.raw)

    def test_a_long_title_is_no_mistake(self):
        for name, body in {"ui.sh": "m_new; m_add First x 0; m_run 'Choose which components to install on this machine' one || true\n",
                           "ui.py": "from ui import Quit\ntry: ui.menu('Choose which components to install on this machine', [('First', 'x', '')])\nexcept Quit: pass\n"}.items():
            with self.subTest(name):
                code, out = self.check(self.program(name, body), text="Choose which components to install on this machine")
                self.assertEqual(code, 0, out)
                self.assertIn(f"{name}: template {name}", out)   # found beside the program

    def test_a_long_label_and_a_long_argument(self):
        label = "Downloading and installing the components that you chose earlier"
        for name, body in {"ui.sh": f"run '{label}' sleep 47.3\n", "ui.py": f"ui.steps(('{label}', ['sleep', '47.3']))\n"}.items():
            with self.subTest(name):
                command = ["sh", "-c", ": " + "x" * 300 + "; exec " + " ".join(self.program(name, body))]
                code, out = self.check(command, text=label, options=["--running"])
                self.assertEqual(code, 0, out)

    def test_steps_with_similar_names_are_no_copies(self):
        body = "run 'Install packages of Node' sleep 1.5\nrun 'Install packages of Ruby' sleep 47.4\n"
        code, out = self.check(self.program("ui.sh", body), text="Install packages of Node", options=["--running"])
        self.assertRegex(out, "40 cols +ok")

    def test_a_bad_layout_is_noticed(self):
        long = "a very long description that goes on and on and on, and then a little more"
        body = f'm_new; m_add First "{long}" 0; m_add Second "{long}" 0; m_run Title one || true\n'
        command = self.program("ui.sh", body)
        self.assertEqual(self.check(command, text="Title")[0], 0)
        ui = self.tmp / "ui.sh"
        ui.write_text(ui.read_text().replace('if [ "$WIDTH" -le "$2" ]; then CUT', "if true; then CUT"))
        code, out = self.check(command, text="Title")
        self.assertEqual(code, 1, out)
        self.assertRegex(out, "40 cols +a line wraps.*; drawing again leaves copies")
        self.assertRegex(out, "120 cols +ok")

    @unittest.skipUnless(Path("/proc/self/stat").exists(), "this system has ps and no /proc")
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
        code, out = self.check(self.program("ui.sh", self.STEPS["ui.sh"]), text="Step A", options=["--running"], before=["bash", "-c", "trap '' HUP INT; exec \"$@\"", "x"])
        self.assertEqual(code, 0, out)

    def test_signals_are_as_in_a_real_terminal(self):
        """Python ignores SIGPIPE, and a program would inherit that"""
        s = self.terminal(["yes", "|", "head", "-n1;", "echo", "do''ne"])
        self.assertTrue(s.until("done"), s.raw)
        s.rest()
        self.assertNotIn("roken pipe", s.raw)

    def test_nohup_goes_on(self):
        bodies = {"ui.sh": "run Step-1 sleep 2; row END\n", "ui.py": "ui.steps(('Step-1', ['sleep', '2'])); ui.row('END')\n"}
        for name in RUN:
            with self.subTest(name):
                s = self.terminal(["sh", "-c", "'trap \"\" HUP; exec " + " ".join(self.program(name, bodies[name])) + "'"])
                self.assertTrue(s.until("Step-1"), s.raw)
                for group in s.children():
                    os.kill(group, signal.SIGHUP)
                self.assertTrue(s.until("END"), s.raw)

    def test_a_shell_that_does_not_start_is_no_result(self):
        dash = self.tmp / "dash"
        dash.write_text("#!/bin/sh\necho no shell today\nexit 1\n")
        dash.chmod(0o755)
        code, out = self.check(["true"], before=["env", f"PATH={self.tmp}:{os.environ['PATH']}"])
        self.assertEqual(code, 2, out)
        self.assertIn("the shell did not start: no shell today", out)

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

    def test_a_failed_step_says_why(self):
        bodies = {"ui.sh": "job a A sh -c 'echo no such package; echo; exit 3' || true; job b B sh -c 'exit 4'; job c C sh -c 'echo fine'; jobs_wait || true; row END\n",
                  "ui.py": "ui.steps(('A', ['sh', '-c', 'echo no such package; echo; exit 3']), ('B', ['sh', '-c', 'exit 4']), ('C', ['sh', '-c', 'echo fine']), ('D', ['/no/such'])); ui.row('END')\n"}
        for name in RUN:
            with self.subTest(name):
                s = self.terminal(self.program(name, bodies[name]))
                self.assertTrue(s.until("END"), s.raw)
                last = re.sub(r"\033\[[0-9;?]*[A-Za-z]", "", s.raw.split("\033[J")[-2])
                self.assertRegex(last, r"A \(\ds\)  no such package")
                self.assertRegex(last, r"B \(\ds\)  exit 4")
                self.assertRegex(last, r"C \(\ds\)\s")
                if name == "ui.py":
                    self.assertRegex(last, r"D \(0s\)  .*No such file")
                self.assertEqual(s.wrong(), [])

    def test_failed_steps_stay_in_sight(self):
        go = self.tmp / "go"
        step = self.tmp / "step"
        step.write_text(f"[ $1 != 2 ] || exit 1\n[ $1 -gt 5 ] || exit 0\nwhile [ ! -e {go} ]; do sleep 0.1; done\n")
        bodies = {"ui.sh": f'for i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do job j$i "Step-$i-" sh {step} $i; done; jobs_wait || true; row END\n',
                  "ui.py": f"ui.steps(*[(f'Step-{{i}}-', ['sh', '{step}', str(i)]) for i in range(1, 16)], at_once=8); ui.row('END')\n"}
        for name in RUN:
            with self.subTest(name):
                go.unlink(missing_ok=True)
                s = self.terminal(self.program(name, bodies[name]))
                end = time.monotonic() + 60
                frame = "Step-1-"
                while "Step-1-" in frame:   # until the good ones made room
                    frame = ([frame] + [f for f in s.raw.split("\033[J")[:-1] if "Step-" in f])[-1]
                    self.assertLess(time.monotonic(), end, s.raw)
                    s.read(0.1)
                self.assertIn("Step-2-", frame)
                self.assertIn("Step-6-", frame)
                go.touch()
                self.assertTrue(s.until("END", 60), s.raw)

    def test_the_answer_names_what_was_chosen(self):
        names = ["Neovim", "tmux", "中文名稱", "Docker", "ripgrep", "lazygit"]
        bodies = {"ui.sh": "m_new; " + "".join(f"m_add {n} '' $ON; " for n in names) + "m_run Pick many; row END\n",
                  "ui.py": f"import os\nui.menu('Pick', [(n, '', '', os.environ['ON'] == '1') for n in {names}], many=True); ui.row('END')\n"}
        for name in RUN:
            for on, cols, want in (("1", 80, "Neovim, tmux, 中文名稱, Docker, ripgrep, lazygit"), ("1", 40, "Neovim, tmux, 中文名稱 +3"), ("0", 80, "none")):
                with self.subTest(name + on + str(cols)):
                    s = self.terminal(["env", "ON=" + on, *self.program(name, bodies[name])], cols, 20)
                    self.assertTrue(s.until("Space toggle"), s.raw)
                    s.rest(0.2)
                    s.type("\n")
                    self.assertTrue(s.until("END"), s.raw)
                    self.assertIn(want + "\033[0m", s.raw)
                    self.assertEqual(s.wrong(), [])

    def test_the_log_of_the_run_before(self):
        for name, step in {"ui.sh": "run A echo $WHAT\n", "ui.py": "import os; ui.steps(('A', ['echo', os.environ['WHAT']]))\n"}.items():
            with self.subTest(name):
                for what in ("first", "second"):
                    s = self.terminal(["env", "WHAT=" + what, *self.program(name, step + {"ui.sh": "row END\n", "ui.py": "ui.row('END')\n"}[name])])
                    self.assertTrue(s.until("END"), s.raw)
                    s.rest(0.3)
                log = self.tmp / ".local/state/prog/run.log"
                self.assertIn("second", log.read_text())
                self.assertIn("first", log.with_name("run.log.1").read_text())
                shutil.rmtree(log.parent)

    def test_every_key_as_it_was_typed(self):
        body = "with ui.keys() as on:\n    print('ready')\n    got = []\n    while (k := ui.key(on)) != 'eof': got.append(k)\nprint('GOT', ascii(got))\n"
        s = self.terminal(self.program("ui.py", body), 200)
        self.assertTrue(s.until("ready"), s.raw)
        s.rest(0.2)
        for keys in ("qJk 中\t\177\016", "\033[5~\033[6~\033[C\033OD\033[3~\033[H", "\033"):
            s.type(keys)
            s.rest(0.8)
        s.type("\004")
        self.assertTrue(s.until("GOT"), s.raw)
        s.rest(0.2)
        want = ["q", "J", "k", " ", "中", "tab", "backspace", "ctrl+n", "pgup", "pgdn", "right", "left", "delete", "home", "esc"]
        self.assertIn(ascii(want), s.raw)

    def test_only_the_look(self):
        self.program("ui.py", "")
        code = ("import signal\nfrom ui import UI\nui = UI('prog', look_only=True)\nassert signal.getsignal(signal.SIGTERM) == signal.SIG_DFL and ui.log is None\n"
                "ui.ok('fine'); print(ui.steps(('A', ['false']), ('B', ['true'])))\n")
        r = subprocess.run([sys.executable, "-c", code], cwd=self.tmp, env={**os.environ, "HOME": str(self.tmp), "XDG_STATE_HOME": ""}, capture_output=True, text=True, stdin=subprocess.DEVNULL)
        self.assertEqual((r.returncode, r.stdout.splitlines()), (0, ["ok fine", "==> A", "==> B", "['A']"]), r.stderr)
        self.assertFalse((self.tmp / ".local").exists())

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
            s = self.terminal(["env", "UI_PLAIN=1", *self.command(name)])
            self.assertTrue(s.until("==> A step that fails"), s.raw)
            self.assertNotIn("\033[", s.raw.replace("\033[2J", ""))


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
    faulthandler.dump_traceback_later(480, exit=True)   # says where it hangs before GitHub ends the job without a word
    unittest.main()
