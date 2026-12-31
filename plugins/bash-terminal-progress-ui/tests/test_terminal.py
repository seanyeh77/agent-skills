"""The demos of both templates leave the terminal as it was, and check_terminal.py notices when one does not."""
import contextlib, faulthandler, importlib.util, os, re, shutil, signal, subprocess, sys, tempfile, time, unittest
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
        for name in ("form.py", *RUN):
            text = (SKILL / "templates" / name).read_text()
            if name == "form.py":
                self.assertEqual(copy(text)[0], 0)
                continue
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
            for name, (code, out) in zip(broken, pool.map(lambda c: self.check(c[0], options=["--wait", "8"]), broken.values())):
                self.assertEqual(code, 1, name + "\n" + out)
                bad = [line.split()[0] for line in out.splitlines() if not line.endswith(" ok") and ": template " not in line]
                self.assertEqual(bad, broken[name][1], out)

    def test_reading_in_the_background_is_noticed(self):
        code, out = self.check(self.command("ui.py", ("            if not self._foreground() and os.isatty(fd):   #", "            if False:   #"), ("[0] and (self._foreground() or not os.isatty(fd))", "[0]")), options=["--wait", "8"])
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
        self.assertEqual(self.check(["true"], options=["--wait", "1"])[0], 2)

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
        code, out = self.check(self.program("ui.sh", body), text="Install packages of Node", options=["--running", "--wait", "8"])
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

    def test_ctrl_c_goes_through_a_process_of_its_own(self):
        """bash itself loses a Ctrl+C, or hangs, about once in 200 times when it comes while it waits for a command"""
        body = """trap 'echo "mine $?" >&3; exit 7' INT; trap 'echo usr1 >&3' USR1
echo "pid $$" >&3
job a "Step A" sleep 1; jobs_wait
trap -p INT USR1 >&3; pgrep -P $$ >&3 || echo "no children" >&3
job b "Step B" sleep 47.3; jobs_wait
"""
        s = self.terminal(self.program("ui.sh", body))
        self.assertTrue(s.until("no children"), s.raw)
        self.assertIn("trap -- 'echo \"mine $?\" >&3; exit 7' SIGINT\r\ntrap -- 'echo usr1 >&3' SIGUSR1", s.raw)
        self.assertTrue(s.until("Step B"), s.raw)
        status = Path("/proc", s.raw.split("pid ")[1].split()[0], "status")
        end = time.monotonic() + 10
        while status.exists() and not (ignored := int(status.read_text().split("SigIgn:")[1].split()[0], 16) & 2) and time.monotonic() < end:
            time.sleep(0.05)
        if status.exists():   # not on macOS
            self.assertTrue(ignored, "bash takes Ctrl+C itself")
        s.type("\003")
        self.assertTrue(s.until("mine"), s.raw)
        self.assertTrue(s.until("$ "), s.raw)
        self.assertNotIn("usr1\r", s.raw.split("Step B")[1])
        s.type("echo code $?\n")
        self.assertTrue(s.until("code 7"), s.raw)
        end = time.monotonic() + 10
        while s.left() and time.monotonic() < end:
            time.sleep(0.1)
        self.assertEqual((s.left(), s.wrong()), ({}, []))

    def test_a_second_ctrl_c_does_not_stop_the_cleaning_up(self):
        body = """eval "fast_$(declare -f procs)"; procs() { sleep 0.6; fast_procs; }
echo "tmp $UI_TMP" >&3
""" + self.STEPS["ui.sh"]
        s = self.terminal(self.program("ui.sh", body))
        self.assertTrue(s.until("Step B"), s.raw)
        s.type("\003")
        time.sleep(0.4)
        s.type("\003")
        self.assertTrue(s.until("$ "), s.raw)
        self.assertEqual(s.wrong(), [], s.raw)
        self.assertFalse(Path(s.raw.split("tmp ")[1].split()[0]).exists())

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

    NAMES = ["Destroy", "Nodes", "net30-user05", "Create", "中文名稱", "gone"] + [f"item{i}" for i in range(20)]

    @staticmethod
    def keys(s, keys):
        for before, k in zip((None, *keys), keys):
            if before == "\033":
                time.sleep(1.2)   # what follows at once belongs to an arrow key
            s.rest(0.15)
            s.type(k)

    def picks(self, name, many, *keys, cols=60, rows=16, at=0):
        """what a menu of NAMES returns after KEYS"""
        body = {"ui.sh": "m_new; " + "".join(f"m_add {n} '' 0 {'gone' if n == 'gone' else ''}; " for n in self.NAMES)
                         + f"if m_run Pick {'many' if many else 'one'} {at}; then row \"GOT ${{M_AT}} ${{M_ON[*]}} END\"; else row LEFT END; fi\n",
                "ui.py": f"from ui import Quit\ntry: ui.row(f\"GOT {{ui.menu('Pick', [(n, '', 'gone' if n == 'gone' else '') for n in {self.NAMES}], {many}, {at})}} END\")\nexcept Quit: ui.row('LEFT END')\n"}[name]
        *command, file = self.program(name, body)
        shutil.copy(file, mine := f"{file}.{at}.{many}")   # programs of other cases run at the same time
        s = self.terminal([*command, mine], cols, rows)
        self.assertTrue(s.until("search"), s.raw)
        self.keys(s, keys)
        self.assertTrue(s.until(" END"), s.raw)
        self.assertEqual(s.wrong(), [])
        got = re.search(r"(GOT .*?|LEFT) END", s.raw)[1]
        if got == "LEFT":
            return None
        if name == "ui.py":
            return eval(got[4:])
        at, *on = map(int, got[4:].split())
        return [i for i, x in enumerate(on) if x] if many else at

    def test_search_in_a_menu(self):
        last = len(self.NAMES) - 1
        cases = [(False, ["/", "d", "e", "s", "\n"], 0), (False, ["/", "NO", "\n"], 1), (False, ["/", "05", "\n"], 2), (False, ["/", "中", "\n"], 4),
                 (False, ["/", "zzz", "\n", "\033", "\n"], 0), (False, ["/", "zzz", "\177\177\177", "cr", "\n"], 3), (False, ["/", "q", "\033", "q"], None),
                 (True, ["/", "des", " ", "\033", "/", "create", " ", "\n"], [0, 3]), (False, ["/", "\004"], None),
                 (False, ["\033[A", "\n"], last), (False, ["\033[A", "\033[B", "\n"], 0), (False, ["\033[F", "\n"], last), (False, ["\033[F", "\033[H", "\n"], 0),
                 (False, ["\033[6~", "\033[5~", "\033[5~", "\n"], 0), (False, ["\033[B"] * 5 + ["\n"], 6)]   # over the one that cannot be chosen
        for name in RUN:
            with self.subTest(name + " start"):
                self.assertEqual(self.picks(name, False, "\n", at=9), 9)
            for kind in (False, True):
                mine = [c for c in cases if c[0] == kind]
                self.picks(name, kind, "\n")   # writes the program before the others copy it
                with ThreadPoolExecutor(5) as pool:
                    for (_, keys, want), got in zip(mine, pool.map(lambda c: self.picks(name, c[0], *c[1]), mine)):
                        with self.subTest(f"{name} {keys}"):
                            self.assertEqual(got, want)

    def test_an_answer_that_is_wrong_is_asked_again(self):
        bodies = {"ui.sh": "ok() { case \"$1\" in [0-9]) ;; *) echo 'one digit' ;; esac; }\nask_line Number 5 ok; row \"GOT $ANSWER END\"\n",
                  "ui.py": "ui.row('GOT ' + ui.line('Number', '5', lambda a: None if len(a) == 1 and a.isdigit() else 'one digit') + ' END')\n"}
        for name in RUN:
            for typed, want, asked in ((["x\n", "7\n"], "7", 2), (["\n"], "5", 1)):
                with self.subTest(name + want):
                    s = self.terminal(self.program(name, bodies[name]))
                    self.assertTrue(s.until("Number"), s.raw)
                    self.keys(s, typed)
                    self.assertTrue(s.until(f"GOT {want} END"), s.raw)
                    self.assertEqual((s.raw.count("Number"), s.raw.count("one digit")), (asked, asked - 1))

    def test_steps_that_are_functions(self):
        body = """import subprocess, time
def good(log):
    print("stage one", file=log); time.sleep(0.6)
    ui.warn("careful"); subprocess.run(["echo", "from a command"], stdout=log); time.sleep(0.6)
    return "2 files"
def bad(log):
    raise ValueError("no such thing\\nmore")
def ends(log):
    ui.die("it ends")
print("FAILED", ui.steps(("Good", good), ("Bad", bad), ("Ends", ends), ("Cmd", ["true"])), "END")
"""
        s = self.terminal(self.program("ui.py", body))
        self.assertTrue(s.until(" END"), s.raw)
        self.assertEqual(s.wrong(), [])
        text = re.sub(r"\033\[[0-9;?]*[A-Za-z]", "", s.raw)
        for want in ("stage one", "from a command", "Good (1s)  2 files", "Bad (0s)  no such thing", "! careful", "it ends", "FAILED ['Bad', 'Ends']"):
            self.assertIn(want, text)
        self.assertEqual(text.count("! careful"), 1)   # above the steps, not drawn over or again
        self.assertIn("ValueError", (self.tmp / ".local/state/prog/run.log").read_text())
        r = subprocess.run(self.program("ui.py", body), capture_output=True, text=True, stdin=subprocess.DEVNULL, start_new_session=True)
        self.assertIn("ok Good  2 files", r.stdout)
        self.assertIn("!! careful", r.stderr)

    def test_leaving_while_a_function_runs(self):
        body = "import subprocess\nui.steps(('Step A', lambda log: subprocess.run(['sleep', '47.5'], stdout=log)))\n"
        code, out = self.check(self.program("ui.py", body), text="Step A", options=["--running"])
        self.assertEqual(code, 0, out)

    def test_a_function_stops_with_the_program(self):
        """the command after the one that was running does not start, while the program still cleans up"""
        mark = self.tmp / "mark"
        body = f"""import pathlib, subprocess, time
def two(log):
    print("began", file=log)
    COMMAND1; pathlib.Path({str(mark)!r}).touch(); COMMAND2
try: ui.steps(("Two", two), ("Other", ["sleep", "46.3"]))
except (KeyboardInterrupt, SystemExit): time.sleep(1); print("CLEAN", flush=True); raise
"""
        for command in ('log.run("sleep", "%s")', 'subprocess.run(["sleep", "%s"], stdout=log, check=True)'):
            for how in ("\003", signal.SIGTERM):
                with self.subTest(command + str(how)):
                    s = self.terminal(self.program("ui.py", body.replace("COMMAND1", command % 46.1).replace("COMMAND2", command % 46.2)))
                    self.assertTrue(s.until("began"), s.raw)
                    if how == "\003":
                        s.type(how)
                    else:
                        for group in s.children():
                            os.killpg(group, how)
                    self.assertTrue(s.until("CLEAN"), s.raw)
                    self.assertTrue(s.until("$ "), s.raw)
                    self.assertFalse(mark.exists())
                    self.assertFalse([x for x in s.left().values() if "46." in str(x)])

    def test_cleaning_up_is_left_alone(self):
        """each process gets one signal, and a function has time for its finally"""
        trap = self.tmp / "trap.sh"
        trap.write_text(f"trap 'sleep 1 && touch {self.tmp}/command; exit' TERM INT\necho ready\nwhile :; do sleep 0.1; done\n")
        slow = self.tmp / "slow.sh"
        slow.write_text("trap '' TERM INT\necho ready\nsleep 2\n")
        body = f"""import subprocess
def cleans(log):
    try: log.run("sleep", "45.1")
    finally: log.run("sh", "-c", "sleep 1 && touch {self.tmp}/function")
ui.steps(("Cleans", cleans), ("Slow", lambda log: log.run("sh", "{slow}")), ("Trap", ["dash", "{trap}"]))
"""
        for how in ("\003", signal.SIGTERM):
            with self.subTest(how):
                s = self.terminal(self.program("ui.py", body))
                self.assertTrue(s.until("ready"), s.raw)
                s.rest(0.5)
                if how == "\003":
                    s.type(how)
                else:   # to the program alone, which is the leader of its group
                    for group in s.children():
                        os.kill(group, how)
                self.assertTrue(s.until("$ "), s.raw)
                end = time.monotonic() + 10   # the command cleans up on its own, and late on a busy machine
                for name in ("command", "function"):
                    while not (self.tmp / name).exists() and time.monotonic() < end:
                        time.sleep(0.1)
                    self.assertTrue((self.tmp / name).exists(), name)
                    (self.tmp / name).unlink()

    def test_a_command_in_a_function(self):
        body = """def noisy(log):
    log.run("sh", "-c", "for i in 1 2 3; do echo to stderr >&2; sleep 0.3; done")
def fails(log):
    log.run("sh", "-c", "echo its reason; exit 3")
def silent(log):
    print("copying", file=log); log.run("sh", "-c", "exit 3")
def caught(log):
    import subprocess
    print("copying", file=log); subprocess.run(["sh", "-c", "echo disk full >&2; exit 4"], capture_output=True, check=True)
def head(log):
    ui.section("Heading"); assert log.run("false", check=False).returncode == 1
print("FAILED", ui.steps(("Noisy", noisy), ("Fails", fails), ("Head", head), ("Silent", silent), ("Caught", caught)), "END")
"""
        s = self.terminal(self.program("ui.py", body))
        self.assertTrue(s.until("END"), s.raw)
        self.assertRegex(re.sub(r"\033\[[0-9;?]*[A-Za-z]", "", s.raw), r"Fails \(\ds\)  its reason")
        self.assertRegex(s.raw, r"Silent .*sh: exit 3")
        self.assertRegex(s.raw, r"Caught .*disk full")
        self.assertIn("FAILED ['Fails', 'Silent', 'Caught']", s.raw)
        self.assertEqual(s.wrong(), [])
        self.assertIn("to stderr", (self.tmp / ".local/state/prog/run.log").read_text())

    def test_nothing_is_picked_without_a_terminal(self):
        r = subprocess.run(self.program("ui.py", "print('GOT', ui.pick('Which', [('a', '', ''), ('b', '', '')]))\n"), input="\n", capture_output=True, text=True, start_new_session=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("needs a terminal: Which", r.stderr)

    def test_a_broken_check_lets_nothing_pass(self):
        for check in ("chekc", "unset_name"):
            s = self.terminal(self.program("ui.sh", "unset_name() { echo $nothing_like_this; }\nask_line Number 5 " + check + "; row PASSED\n"))
            self.assertTrue(s.until("Number"), s.raw)
            s.type("x\n")
            self.assertTrue(s.until("failed ("), s.raw)
            self.assertNotIn("PASSED", s.raw)

    def test_fields_and_options_that_change(self):
        shutil.copy(SKILL / "templates/form.py", self.tmp / "form.py")
        many = [("a", "", ""), ("b", "", "full"), ("c", "", "")]
        cases = [
            # the field with the cursor stays the one, also when another comes above it
            ("lambda a: ([Field('pw', 'Password', 'x')] if a.get('auth') == 'password' else []) + [Field('auth', 'Auth', 'key', [('key', '', ''), ('password', '', '')]), Field('n', 'Name', 'n')]",
             {}, ["\033[C", "\033[C", "\033[C", *["\033[B"] * 2, "\n"], {"auth": "password", "pw": "x", "n": "n"}),
            (f"[Field('t', 'Tools', ['gone', 'b', 'c'], {many}, many=True)]", {}, ["\033[B", "\n"], {"t": ["c"]}),
            (f"[Field('t', 'Tools', [], {many}, many=True)]", {"t": ["gone", "a"]}, ["\033[B", "\n"], {"t": ["a"]}),
            ("[Field('t', 'Tool', 'x', []), Field('n', 'Name', 'n')]", {}, ["y", "\n", *["\033[B"] * 2, "\n", "\033[C", "\033"], {"t": "", "n": "n"}),
            ("[Field('t', 'Tool', 'b', [('b', '', 'full')])]", {}, ["\n", "\033[C", " ", "\033"], {"t": ""}),
        ]
        for i, (fields, answers, keys, want) in enumerate(cases):
            with self.subTest(fields):
                s = self.terminal(self.program("ui.py", f"from form import Field, form\na = {answers}\ntry: form(ui, 'Title', {fields}, a)\nexcept ui.Quit: pass\nprint('GOT', a, 'END')\n"))
                self.assertTrue(s.until("Esc quit"), s.raw)
                self.keys(s, keys)
                self.assertTrue(s.until(" END"), s.raw)
                self.assertEqual(eval(re.search(r"GOT (.*) END", s.raw)[1]), want)
                self.assertEqual("nothing can be chosen" in s.raw, i > 2)

    def test_an_old_form_beside_the_program_is_noticed(self):
        (self.tmp / "form.py").write_text((SKILL / "templates/form.py").read_text().replace("please answer", "answer"))
        out = self.check(self.program("ui.py", "ui.menu('Where', [('a', '', '')])\n"), text="Where")[1]
        self.assertIn("form.py was changed by hand", out)

    def test_a_quiet_step_is_noticed(self):
        s = self.terminal(self.program("ui.py", "ui.QUIET = 2\nui.steps(('Hangs', ['sleep', '4'])); ui.row('END')\n"))
        self.assertTrue(s.until("END"), s.raw)
        self.assertIn("no output for 2s", s.raw)
        self.assertNotIn("no output for 1s", s.raw)

    def form(self, *keys, answers="{}", cols=60, rows=30):
        shutil.copy(SKILL / "templates/form.py", self.tmp / "form.py")
        body = f"""from form import Field, form
def fields(a):
    more = [Field('newnet', 'Its name', check=lambda v: None if v != 'bad' else 'not that')] if a.get('net') == 'new' else []
    return [Field('name', 'Name', 'web'), Field('net', 'Network', 'lab', [('new', '', ''), ('no', '', 'full'), ('lab', 'about lab', '')]), *more,
            Field('tools', 'Tools', [], [('git', '', ''), ('vim', '', '')], many=True), Field('ssh', 'Open ssh', True), Field('disk', 'Disk', empty='default')]
a = {answers}
try: form(ui, 'New server', fields, a, lambda a: ['make ' + a['name']], 'Create'); print('GOT', ascii(a), 'END')
except ui.Quit: print('LEFT', ascii(a), 'END')
"""
        s = self.terminal(self.program("ui.py", body), cols, rows)
        self.assertTrue(s.until("Esc quit" if cols > 50 else "move"), s.raw)
        self.keys(s, keys)
        self.assertTrue(s.until(" END"), s.raw)
        self.assertEqual(s.wrong(), [])
        got = re.search(r"(GOT|LEFT) (\{.*?\}) END", s.raw)
        return got[1], eval(got[2]), s.raw

    def test_the_form(self):
        up, down = "\033[A", "\033[B"
        plain = {"name": "web", "net": "lab", "tools": [], "ssh": True, "disk": ""}
        how, got, raw = self.form(*[down] * 5, "\n")
        self.assertEqual((how, got), ("GOT", plain))
        self.assertIn("make web", raw)
        how, got, _ = self.form("中", "x", "\n", "\n", "/", "la", "\n", "\n", " ", "\n", " ", "\n", "9", "\n", "\n")
        self.assertEqual((how, got), ("GOT", {"name": "中x", "net": "lab", "tools": ["git"], "ssh": False, "disk": "9"}))
        # a new network brings its field; it has to be answered, and right; back to the list takes the field away
        how, got, raw = self.form(down, "\033[C", *[down] * 5, "\n", "bad", "\n", "\177\177\177ok", *[down] * 4, "\n")
        self.assertEqual((how, got["net"], got["newnet"]), ("GOT", "new", "ok"))
        self.assertIn("please answer", raw)
        self.assertIn("not that", raw)
        how, got, _ = self.form(down, "\033[C", down, up, "\n", "\033[B", "\n", *[down] * 3, "\n")
        self.assertEqual((how, got["net"]), ("GOT", "lab"))
        # kept answers, one of them no option any more
        how, got, _ = self.form(up, *[down] * 5, "\n", answers="{'name': 'kept', 'net': 'removed'}")
        self.assertEqual((got["name"], got["net"]), ("kept", "lab"))

    def test_leaving_the_form(self):
        self.assertEqual(self.form("\033")[0], "LEFT")                       # nothing changed: at once
        how, got, raw = self.form("a", "\033", "b", "\033", "\033")
        self.assertEqual((how, got["name"]), ("LEFT", "ab"))                 # the caller still has what was typed
        self.assertIn("Esc again", raw)
        self.assertEqual(self.form("a", "\004")[0], "LEFT")

    def test_the_form_passes(self):
        shutil.copy(SKILL / "templates/form.py", self.tmp / "form.py")
        shutil.copy(SKILL / "templates/ui.py", self.tmp / "ui.py")
        code, out = self.check(["env", f"HOME={self.tmp}", "XDG_STATE_HOME=", sys.executable, str(self.tmp / "form.py")], text="New server", options=["--wait", "8"])
        self.assertRegex(out, r"(?m)^q +the program did not end")   # q is a letter there
        self.assertEqual([line for line in out.splitlines() if not line.startswith(("q ", "ui.py", "form.py")) and not line.endswith(" ok")], [], out)

    def test_the_form_in_a_small_window(self):
        how, got, _ = self.form(*["\033[B"] * 5, "\n", cols=40, rows=8)
        self.assertEqual(how, "GOT")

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

    def test_two_programs_that_start_together(self):
        """the other one moves the log of the run before between the look and the move"""
        fake = self.tmp / "bin/mv"
        fake.parent.mkdir()
        fake.write_text(f'#!/bin/sh\n{shutil.which("mv")} "$2" "$2.other"; exec {shutil.which("mv")} "$@"\n')
        fake.chmod(0o755)
        log = self.tmp / ".local/state/prog/run.log"
        for name, end in {"ui.sh": "row END\n", "ui.py": "ui.row('END')\n"}.items():
            with self.subTest(name):
                command = self.program(name, end)
                file = Path(command[-1])
                if name == "ui.py":
                    file.write_text("import pathlib\nmove = pathlib.Path.replace\npathlib.Path.replace = lambda a, b: (a.unlink(), move(a, b))\n" + file.read_text())
                log.parent.mkdir(parents=True, exist_ok=True)
                log.write_text("before\n")
                s = self.terminal(["env", f"PATH={fake.parent}:$PATH", *command])
                self.assertTrue(s.until("END\n"), s.raw)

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

    def test_steps_that_end_at_once(self):
        """The process that takes Ctrl+C was told to stop before it could hear it, and the program waited for ever (6 of 40 programs like these)"""
        program = self.program("ui.sh", "for k in $(seq 40); do int_away; int_back; done; echo done\n")
        many = [subprocess.Popen(program, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, text=True, start_new_session=True) for _ in range(30)]
        try:
            for p in many:
                self.assertEqual(p.communicate(timeout=60)[0], "done\n")
        finally:
            for p in many:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(p.pid, signal.SIGKILL)
                p.communicate()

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
            with ThreadPoolExecutor(10) as pool:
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
