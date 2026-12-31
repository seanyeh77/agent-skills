#!/usr/bin/env python3
"""Terminal UI for Python 3.9 and later, standard library only: header, result lines, steps, countdown, menus, questions.

Copy it beside a program (or paste it from >>> to <<<), then: ui = UI("name", "description").
Try it: python3 ui.py demo"""
# >>> bash-terminal-progress-ui ui.py (keep this line and the last one: check_terminal.py compares what is between them)
import contextlib, ctypes, math, os, re, select, signal, subprocess, sys, tempfile, threading, time, traceback, unicodedata
from pathlib import Path

try:
    import termios, tty
except ImportError:   # Windows: plain text, no questions
    termios = None


class Quit(Exception):
    """q, Esc or Ctrl+D at a question"""


class UI:
    Quit = Quit
    QUIET = 120   # seconds without new output after which a step is shown as quiet
    CODES = {"bold": "1", "dim": "2", "red": "31", "green": "32", "yellow": "33", "cyan": "36"}

    def __init__(self, name, about="", facts="", look_only=False):
        """LOOK_ONLY: no header, log or signal handlers, for a program that has its own; ui.log may be set to a Path"""
        env = os.environ
        self.out, self.held = sys.stdout, b""
        self.ui = bool(termios) and self.out.isatty() and env.get("TERM", "dumb") != "dumb" and not env.get("CI") and env.get("UI_PLAIN") != "1"
        self.color = self.ui and not env.get("NO_COLOR")
        utf = re.search("utf-?8", env.get("LC_ALL") or env.get("LC_CTYPE") or env.get("LANG") or "", re.IGNORECASE)
        names = ("ok", "bad", "warn", "dot", "on", "off", "no", "bar", "more", "move")
        self.sym = dict(zip(names, ("✓", "✗", "!", "·", "◉", "○", "·", "┃", "…", "↑↓") if utf else
                                   ("ok", "xx", "!", "-", "[x]", "[ ]", " - ", "|", "...", "Up/Down")))
        self.frames = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏" if utf else "|/-\\"
        self.answered = False   # the line above is an answered menu: the next one closes up to it
        self.above = None   # while steps are drawn: lines that wait to be printed above them
        self.log = None
        if look_only:
            return
        self.log = Path(env.get("XDG_STATE_HOME") or Path.home() / ".local/state") / name / "run.log"
        self.log.parent.mkdir(parents=True, exist_ok=True)
        try:   # why the last run failed is still there after a new one; another start may move it first
            if self.log.stat().st_size:
                self.log.replace(self.log.with_name("run.log.1"))
        except FileNotFoundError:
            pass
        self.log.write_bytes(b"")
        for sig in ("SIGTERM", "SIGQUIT", "SIGHUP"):   # without a handler, finally does not run and the terminal stays broken
            if hasattr(signal, sig) and signal.getsignal(getattr(signal, sig)) != signal.SIG_IGN:   # nohup: goes on
                signal.signal(getattr(signal, sig), self._end)
        if self.ui:
            self.write(f"\n  {self.paint(name, 'bold')}  {self.paint(self.cut(about, self.size()[0] - len(name) - 5), 'dim')}\n")
            self.write(f"  {self.paint(self.cut(facts, self.size()[0] - 3), 'dim')}\n\n" if facts else "\n")

    @staticmethod
    def _end(number, _frame):
        raise SystemExit(128 + number)

    # ---- text ----
    def write(self, text):
        self.out.write(text)
        self.out.flush()

    def paint(self, text, *styles):
        if not self.color or not text:
            return text
        return "".join(f"\033[{self.CODES[s]}m" for s in styles) + text + "\033[0m"

    def size(self):
        """(columns, rows), measured at every draw: the window can change"""
        try:
            cols, rows = os.get_terminal_size(self.out.fileno())
        except (OSError, ValueError):
            cols = rows = 0
        return cols or 80, rows or 24

    @staticmethod
    def width(text):
        return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)

    def cut(self, text, room):
        """cut to ROOM columns: a line that wraps leaves a copy of itself at every redraw"""
        text = "".join(c if c.isprintable() else " " for c in re.sub(r"\033\[[0-9;?]*[A-Za-z]", "", text))
        if self.width(text) <= room:
            return text
        while text and self.width(text) + len(self.sym["more"]) > room:
            text = text[:-1]
        return (text + self.sym["more"])[:max(room, 0)]

    # ---- lines ----
    def _print(self, text, out=None):
        """also from a step that is a function: then above the steps, which are drawn again under it"""
        if self.above is None or (out and not out.isatty()):
            print(text, file=out or self.out, flush=True)
        else:
            self.above += text.split("\n")

    def _line(self, mark, colour, plain, text, out=None):
        self._print(f"  {self.paint(self.sym[mark], colour)} {text}" if self.ui else f"{plain} {text}", out)

    def info(self, text): self._line("dot", "cyan", "==>", text)
    def ok(self, text): self._line("ok", "green", "ok", text)
    def warn(self, text): self._line("warn", "yellow", "!!", text, sys.stderr)
    def row(self, text): self._print(f"    {text}" if self.ui else f"   {text}")
    def note(self, text): self.row(self.paint(text, "dim"))
    def section(self, name): self._print(f"\n  {self.paint(name, 'bold')}" if self.ui else f"{name}:")

    def die(self, text):
        if self.ui and self.above is None:
            self.write("\r\033[K\n")
        self._line("bad", "red", "xx", text, sys.stderr)
        raise SystemExit(1)

    # ---- keys ----
    @staticmethod
    def _foreground():
        """a background program that changes the terminal is stopped by the system (SIGTTOU)"""
        try:
            fd = sys.stdin.fileno()
            try:
                return termios is not None and os.tcgetpgrp(fd) == os.getpgrp()
            except OSError:   # a terminal without job control (setsid): nothing is stopped there
                return os.isatty(fd)
        except (ValueError, AttributeError):   # AttributeError: stdin is closed, sys.stdin is None
            return False

    def _hidden(self):
        """in the background, where drawing would go over the shell; stdin does not matter: it may be a pipe"""
        try:
            return os.tcgetpgrp(self.out.fileno()) != os.getpgrp()
        except (OSError, ValueError):
            return False

    @contextlib.contextmanager
    def keys(self, hide=True, drop=False):
        """Keys one by one and not shown; the terminal is put back however this ends, and before Ctrl+Z stops the program.
        Yields on(): call it in every round of the loop. True means that the program is back from Ctrl+Z: draw again.
        DROP: keys pressed meanwhile are thrown away; they would answer the next question, or go to the shell."""
        before, self.held = None, b""

        def on():
            # looks at the terminal and does not wait for SIGCONT: bash sends none to a job that still runs
            nonlocal before
            if not self._foreground():
                return False
            fd = sys.stdin.fileno()
            now = termios.tcgetattr(fd)
            if before and not now[3] & termios.ICANON:
                return False
            back, before = before is not None, before or now
            tty.setcbreak(fd, termios.TCSADRAIN)   # the default, TCSAFLUSH, throws away keys typed ahead
            if hide:
                os.write(self.out.fileno(), b"\033[?25l")   # unbuffered: Ctrl+Z can come in the middle of a write
            return back

        def off(when=termios.TCSADRAIN if termios else 0):
            if before and self._foreground():
                termios.tcsetattr(sys.stdin.fileno(), when, before)
                if hide:
                    os.write(self.out.fileno(), b"\033[?25h")

        def pause(*_):
            off()
            continued = []
            signal.signal(signal.SIGCONT, lambda *_: continued.append(True))
            signal.signal(signal.SIGTSTP, signal.SIG_DFL)
            signal.raise_signal(signal.SIGTSTP)   # stops here until fg or bg
            signal.signal(signal.SIGTSTP, pause)
            signal.signal(signal.SIGCONT, signal.SIG_DFL)
            if not continued:   # no shell to go back to (ssh HOST COMMAND): the system did not stop it
                on()

        pausable = termios and signal.getsignal(signal.SIGTSTP) == signal.SIG_DFL
        try:
            if pausable:
                signal.signal(signal.SIGTSTP, pause)
            on()
            yield on
        finally:
            if pausable:
                signal.signal(signal.SIGTSTP, signal.SIG_DFL)
            off(*[termios.TCSAFLUSH] if drop and termios else [])

    def key(self, on):
        """One key inside "with ui.keys() as on". What was typed is one character, as it was typed (also " " and "中"); the others
        have names: enter esc tab backspace delete up down left right home end pgup pgdn ctrl+a..z, "" for an unknown one,
        eof (Ctrl+D or no terminal any more), again (back from Ctrl+Z: draw everything again)."""
        fd = sys.stdin.fileno()   # os.read: the buffer of sys.stdin hides the rest of an arrow key from select
        while not self.held:
            if on():
                return "again"
            if not self._foreground() and os.isatty(fd):   # what is typed now is for the shell; a read would stop the program (SIGTTIN)
                time.sleep(0.1)
            elif select.select([fd], [], [], 0.2)[0] and (self._foreground() or not os.isatty(fd)):
                break
        try:
            key, self.held = self.held or os.read(fd, 1), b""
        except OSError:   # the terminal is closed
            return "eof"
        if key in (b"", b"\x04"):   # Ctrl+D
            return "eof"
        if key != b"\033":
            names = {b"\r": "enter", b"\n": "enter", b"\t": "tab", b"\x7f": "backspace", b"\b": "backspace"}
            if key in names or key < b" ":
                return names.get(key) or (f"ctrl+{chr(key[0] + 96)}" if key[0] in range(1, 27) else "")
            for _ in range((key >= b"\xc0") + (key >= b"\xe0") + (key >= b"\xf0")):   # the rest of a UTF-8 character
                if select.select([fd], [], [], 0.5)[0]:
                    key += os.read(fd, 1)
            return key.decode("utf-8", "replace")[:1]
        rest = b""
        while select.select([fd], [], [], 0.05 if rest else 0.5)[0]:
            rest += os.read(fd, 1)
            if rest[:1] not in (b"[", b"O"):
                self.held, rest = rest, b""   # typed soon after Esc: the next key
                break
            if len(rest) > 1 and rest[-1] >= 0x40:
                break
        if not rest:
            return "esc"
        names = {b"A": "up", b"B": "down", b"C": "right", b"D": "left", b"H": "home", b"F": "end"}
        tilde = {b"1": "home", b"3": "delete", b"4": "end", b"5": "pgup", b"6": "pgdn", b"7": "home", b"8": "end"}
        return (tilde.get(rest[1:-1], "") if rest[-1:] == b"~" else names.get(rest[-1:], "")) if len(rest) > 1 else ""

    def _press(self, on):
        """the key as the menu and the questions understand it"""
        key = self.key(on)
        return {" ": "space", "k": "up", "j": "down", "esc": "q", "eof": "q"}.get(key, key.lower())

    # ---- questions ----
    def _need(self, question):
        if not self.ui or not self._foreground():
            self.die(f"this asks questions and needs a terminal: {question}")

    def menu(self, title, options, many=False, at=0, leave="quit"):
        """OPTIONS: (name, description, why it cannot be chosen or "", chosen at the start). Returns an index, or a list with MANY.
        AT: where the cursor starts. LEAVE: what q does, for the help line ("back" in a menu under another one: catch Quit there)."""
        self._need(title)   # before the blank line
        self.write("\n")
        got = self.pick(title, options, many, at, leave)
        if got is None:
            raise Quit
        if self.answered:   # the blank line before the menu goes too
            self.write("\033[1A")
        self.answered = True
        # cut the title first, so that the answer is always seen
        cols = self.size()[0]
        room = max((cols - 7) // 2, cols - 7 - self.width(title))
        answer = self._names([options[i][0] for i in got], room) if many else self.cut(options[got][0], room)
        self.write(f"  {self.paint(self.sym['ok'], 'green')} {self.cut(title, cols - 7 - self.width(answer))}  {self.paint(answer, 'bold')}\n")
        return got

    @staticmethod
    def _found(query, option):
        """every word of QUERY starts a word of the option: "des" finds Destroy and not Nodes; digits and Chinese anywhere"""
        text = " ".join(option[:3]).lower()
        return all(re.search(("(?<![a-z])" if "a" <= word[0] <= "z" else "") + re.escape(word), text) for word in query.lower().split())

    def pick(self, title, options, many=False, at=0, leave="quit"):
        """The menu itself, for parts of your own: leaves nothing on the screen; None after q or Esc."""
        self._need(title)
        if all(o[2] for o in options):
            self.die(f"nothing can be chosen: {title}")
        chosen = {i for i, o in enumerate(options) if many and len(o) > 3 and o[3] and not o[2]}
        find, top, drawn, sym = None, 0, 0, self.sym   # find: what was typed after /, None when not searching
        keys = "Space toggle  Enter continue" if many else "Enter choose"
        with self.keys() as on:
            while True:
                shown = [i for i, o in enumerate(options) if not find or self._found(find, o)]
                can = [i for i in shown if not options[i][2]]
                if can and at not in can:
                    at = min((i for i in can if i > at), default=can[0])
                cols, height = self.size()
                rows = max(min(height - 7, len(shown)), 1)   # one line less than fits: tmux keeps a copy of a cleared full screen
                row = shown.index(at) if at in shown else 0
                top = max(min(top, row, len(shown) - rows), row - rows + 1, 0)
                below = len(shown) - top - rows
                name_w = min(max(self.width(o[0]) for o in options), max(cols - 8 - len(sym["on"]), 1))
                if find is None:
                    head, ways = self.cut(title, cols - 3), f"{keys}  q {leave}" + ("  / search" if len(options) > 8 else "")
                else:
                    head, ways = self.cut(title, (cols - 7) // 2), f"{keys}  Esc show all"
                lines = ["  " + self.paint(head, "bold") + ("" if find is None else self.paint("  /" + self.cut(find, cols - self.width(head) - 8) + "_", "cyan")),
                         self.paint(self.cut(f"    {sym['more']} {top} more above", cols - 1), "dim") if top else ""]
                for i in shown[top:top + rows]:
                    name, about, no = options[i][:3]
                    name, ticked = self.cut(name, name_w), i in chosen if many else i == at
                    mark = self.paint(sym["no" if no else "on" if ticked else "off"], "green" if ticked else "dim")
                    pad = " " * (name_w - self.width(name) + 2)
                    name = self.paint(name, "cyan", "bold") if i == at else self.paint(name, "dim") if no else name
                    lines.append(f" {self.paint(sym['bar'], 'cyan') if i == at else ' '} {mark} {name}{pad}"
                                 + self.paint(self.cut(no or about, cols - name_w - len(sym["on"]) - 7), "dim"))
                if not shown:
                    lines.append(self.paint("    nothing found", "dim"))
                lines += [self.paint(self.cut(f"    {sym['more']} {below} more below", cols - 1), "dim") if below > 0 else "",
                          "  " + self.paint(self.cut(f"{sym['move']} move  {ways}", cols - 3), "dim")]
                self.write((f"\033[{drawn}A" if drawn else "") + "".join(f"\r{line}\033[K\n" for line in lines) + "\033[J")
                drawn = len(lines)
                key = self._press(on) if find is None else self.key(on)
                step = {"up": -1, "down": 1, "pgup": -rows, "pgdn": rows, "home": -len(options), "end": len(options)}.get(key)
                if key == "again":
                    drawn = 0
                    self.write("\n")
                elif key == "enter" and (can or many):
                    break
                elif step and can:   # one step goes round at the ends, a page stops there
                    n = can.index(at) + step
                    at = can[n % len(can) if key in ("up", "down") else max(0, min(n, len(can) - 1))]
                elif key in ("space", " ") and many:
                    chosen ^= {at} if can else set()
                elif find is None:
                    if key == "q":
                        break
                    find = "" if key == "/" else None
                elif key == "eof":
                    break
                elif key == "esc" or (key == "backspace" and not find):
                    find = None
                elif key == "backspace":
                    find = find[:-1]
                elif len(key) == 1:
                    find += key
        self.write(f"\033[{drawn}A\r\033[J")
        return None if key != "enter" else sorted(chosen) if many else at

    def _names(self, names, room):
        """a, b, c +4: as many as fit"""
        for n in range(len(names), 0, -1):
            more = f" +{len(names) - n}" if n < len(names) else ""
            text = ", ".join(names[:n])
            if n == 1 or self.width(text + more) <= room:
                return self.cut(text, room - len(more)) + more
        return "none"

    def yes(self, question):
        """Default yes, one key, no Enter. Only for what can be undone."""
        self._need(question)
        key = "again"
        with self.keys(hide=False) as on:
            while key not in ("y", "n", "q", "enter"):
                if key == "again":
                    self.write(f"\n  {self.paint(question, 'bold')} {self.paint('[Y/n]', 'dim')} ")
                key = self._press(on)
        if key == "q":
            self.write("\n")
            raise Quit
        self.write("no\n" if key == "n" else "yes\n")
        return key != "n"

    def sure(self, question):
        """Default no, for what cannot be undone. Keys typed ahead are dropped and the whole line must be y, so that a pasted
        command with a y in it does not count."""
        self._need(question)
        termios.tcflush(sys.stdin.fileno(), termios.TCIFLUSH)
        return self.line(question, "y/N").lower() in ("y", "yes")

    def line(self, question, default="", check=None):
        """One line, ends with Enter. CHECK(answer) returns what is wrong with it, or None: it is shown and asked again.
        Not input(): it buffers later lines, which the flush in sure() does not reach."""
        self._need(question)
        while True:
            self.write(f"\n  {self.paint(question, 'bold')} " + (self.paint(f"[{default}]", "dim") + " " if default else ""))
            typed = b""
            while not typed.endswith(b"\n"):
                byte = os.read(sys.stdin.fileno(), 1)
                if not byte:
                    self.write("\n")
                    raise Quit
                typed += byte
            answer = typed.decode("utf-8", "replace").strip() or default
            problem = check and check(answer)
            if not problem:
                return answer
            self.warn(problem)

    # ---- waiting ----
    @staticmethod
    def _tree(pid):
        """PID and everything it started, parents first: a signal to a program does not reach its children"""
        pairs, found = [], [pid]
        for stat in Path("/proc").glob("[0-9]*/stat"):   # first: small images have no ps
            with contextlib.suppress(OSError):   # ended meanwhile
                pairs.append((int(stat.parent.name), int(stat.read_text(errors="replace").rpartition(")")[2].split()[1])))
        if not pairs:
            with contextlib.suppress(OSError):
                out = subprocess.run(["ps", "-A", "-o", "pid=", "-o", "ppid="], capture_output=True, text=True).stdout
                pairs = [tuple(map(int, line.split())) for line in out.splitlines()]
        for parent in found:
            found += [p for p, pp in pairs if pp == parent]
        return found

    @staticmethod
    def _kill(pids):
        for pid in pids:
            with contextlib.suppress(OSError):
                os.kill(pid, signal.SIGTERM)

    def countdown(self, seconds, text):
        """TEXT(seconds left) in one line that is drawn again every second"""
        end, i = time.monotonic() + seconds, 0
        if not self.ui:
            print(f"==> {text(math.ceil(seconds))}", flush=True)
            return time.sleep(seconds)
        with self.keys(drop=True) as on:
            while (left := end - time.monotonic()) > 0:
                on()
                line = self.cut(text(math.ceil(left)), self.size()[0] - 5)
                if not self._hidden():
                    self.write(f"\r\033[K  {self.paint(self.frames[i % len(self.frames)], 'cyan')} {self.paint(line, 'dim')}")
                i += 1
                time.sleep(min(1, left))
        if not self._hidden():
            self.write("\r\033[K")

    class _Call(threading.Thread):
        """a step that is a Python function, with what steps() uses of a process"""
        def __init__(self, function, log):
            super().__init__(daemon=True)   # one that does not let itself be stopped ends with the program
            self.function, self.log, self.returncode, self.said = function, log, None, ""
            log.run = self.command
            self.start()

        def command(self, *command, **more):
            size = os.fstat(self.log.fileno()).st_size
            try:
                return subprocess.run(command, **{"stdin": subprocess.DEVNULL, "stdout": self.log, "stderr": self.log, "check": True, **more})
            except subprocess.CalledProcessError as e:
                e.told = os.fstat(self.log.fileno()).st_size > size
                raise

        def run(self):
            code = 1
            try:
                self.said = str(self.function(self.log) or "")
                code = 0
            except subprocess.CalledProcessError as e:
                if not getattr(e, "told", False):   # else its last line in the log says why
                    said = e.stderr or e.output or ""
                    said = (said.decode("utf-8", "replace") if isinstance(said, bytes) else said).strip()
                    name = e.cmd if isinstance(e.cmd, str) else str(e.cmd[0])
                    self.said = (said.splitlines() or [f"{name}: exit {e.returncode}"])[-1]
                    with contextlib.suppress(Exception):
                        print(said, e, sep="\n", file=self.log)
            except BaseException as e:   # also SystemExit, from ui.die
                self.said = type(e).__name__
                with contextlib.suppress(Exception):   # it closed its log
                    traceback.print_exc(file=self.log)
                    self.said = "" if isinstance(e, SystemExit) else (str(e).strip().splitlines() or [self.said])[0]
            finally:
                with contextlib.suppress(Exception):   # the disk is full
                    self.log.close()
                self.returncode = code

        def stop(self):
            """it ends at its next line of Python; steps() ends the command that it waits for"""
            if self.is_alive():
                ctypes.pythonapi.PyThreadState_SetAsyncExc(ctypes.c_ulong(self.ident), ctypes.py_object(SystemExit))

        def poll(self):
            return self.returncode

    def steps(self, *steps, at_once=4):
        """Runs (label, [command, ...]) pairs, at most AT_ONCE together, one line each; output goes to the log.
        Instead of a command a function(log): print(..., file=log) says what it is doing, log.run("git", "pull") runs a command
        without a terminal and raises when it fails. What the function returns stands behind its label, an exception makes it
        failed. ui.info, ui.warn, ... print above the steps. At Ctrl+C the command it waits for is ended, then it gets SystemExit
        and has 5 seconds for its own finally.
        Returns the labels that failed."""
        waiting, running, done, start = list(enumerate(steps)), {}, {}, {}
        others = set(self._tree(os.getpid())) if any(callable(c) for _, c in steps) else None
        drawn = tick = 0

        def tail(log):
            size = os.fstat(log.fileno()).st_size   # pread: the program writes at the position of the same file
            return os.pread(log.fileno(), 2000, max(size - 2000, 0)).decode("utf-8", "replace").splitlines()

        def line(i):
            label, cols = steps[i][0], self.size()[0]
            if i in done:
                code, secs, why = done[i]
                sym, colour = ("ok", "green") if code == 0 else ("warn", "yellow")
                label = self.cut(label, cols - 12)
                room = cols - self.width(label) - len(str(secs)) - 11
                why = "  " + self.cut(why, room) if why and room > 3 else ""
                return f"  {self.paint(self.sym[sym], colour)} {label} {self.paint(f'({secs}s){why}', 'dim')}"
            if i not in running:
                return "  " + self.paint(f"{self.sym['off']} {self.cut(label, cols - 8)}", "dim")
            label, last = self.cut(label, cols - 14), (tail(running[i][1]) or [""])[-1]
            room = max(cols - self.width(label) - 14, 0)
            quiet = int(time.time() - os.fstat(running[i][1].fileno()).st_mtime)   # slow, or does it hang?
            if quiet >= self.QUIET:
                last = f"no output for {quiet}s  {last}"
            return (f"  {self.paint(self.frames[tick % len(self.frames)], 'yellow' if quiet >= self.QUIET else 'cyan')} {label} "
                    + self.paint(f"{int(time.monotonic() - start[i])}s  {self.cut(last, room) if room > 3 else ''}", "dim"))

        with tempfile.TemporaryDirectory() as tmp, self.keys(drop=True) if self.ui else contextlib.nullcontext(lambda: False) as on:
            self.above = [] if self.ui else None
            try:
                while len(done) < len(steps):
                    while waiting and len(running) < at_once:
                        i, (label, command) = waiting.pop(0)
                        log = open(Path(tmp) / str(i), "w+b")
                        start[i] = time.monotonic()
                        if not self.ui:
                            print(f"==> {label}", flush=True)
                        if callable(command):
                            running[i] = self._Call(command, open(Path(tmp) / str(i), "a", buffering=1, encoding="utf-8", errors="replace")), log
                            continue
                        try:   # no terminal for it: a question inside a step would hang unseen
                            running[i] = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=log, stderr=log), log
                        except OSError as e:
                            log.write(f"{e}\n".encode())
                            log.close()
                            done[i] = 127, 0, str(e)
                    for i, (p, log) in list(running.items()):
                        if p.poll() is not None:
                            said = [x for x in tail(log) if self.cut(x, 200).strip()] if p.returncode else []
                            said = [p.said] if isinstance(p, self._Call) and p.said else said
                            log.close()   # a failed one says why: its last line
                            done[i] = p.returncode, int(time.monotonic() - start[i]), said[-1] if said else f"exit {p.returncode}" if p.returncode else ""
                            del running[i]
                    if self.ui and on():
                        drawn = 0
                    if self.ui and (not self._hidden() or len(done) == len(steps)):
                        rows = max(self.size()[1] - 2, 2)   # more lines than the window has cannot be drawn over
                        shown = list(range(len(steps)))
                        over = len(steps) - rows + 1 if len(done) < len(steps) and len(steps) > rows else 0
                        if over:   # finished ones make room first, then the last ones; failed ones stay, and four that are not over
                            left, bad = [i for i in shown if i not in done], [i for i in shown if i in done and done[i][0]]
                            gone = set(([i for i in shown if i in done and i not in bad] + left[:3:-1] + bad + left[3::-1])[:over])
                            shown = [i for i in shown if i not in gone]
                        news = [self.above.pop(0) for _ in self.above[:]]
                        lines = [line(i) for i in shown] + ([self.paint(f"  {self.sym['more']} {over} more", "dim")] if over else [])
                        self.write((f"\033[{drawn}A" if drawn else "") + "".join(f"\r{x}\033[K\n" for x in news + lines) + "\033[J")
                        drawn, tick = len(lines), tick + 1
                    if running:
                        time.sleep(0.2)
            finally:
                late, self.above = self.above, None
                for text in late or []:
                    print(text, file=self.out, flush=True)
                calls = [p for p, _ in running.values() if isinstance(p, self._Call)]
                for p in calls:
                    p.stop()
                mine = {pid for p, _ in running.values() if p not in calls for pid in self._tree(p.pid)}   # each is told once
                theirs = set()   # what the functions wait for; Ctrl+C reached it already, and a new one may be cleaning up
                if calls and sys.exc_info()[0] is not KeyboardInterrupt:
                    theirs = set(self._tree(os.getpid())) - others - mine
                self._kill(mine | theirs)
                end = time.monotonic() + 5
                for p in calls:
                    p.join(max(0, end - time.monotonic()))
                if calls:   # what they left, or did not end in time; not what a command starts for its own cleaning up
                    mine |= {pid for p, _ in running.values() if p not in calls for pid in self._tree(p.pid)}
                    self._kill(set(self._tree(os.getpid())) - others - mine - theirs)
                with self.log.open("ab") if self.log else contextlib.nullcontext() as all_logs:
                    for i in sorted(start):
                        text = (Path(tmp) / str(i)).read_bytes()
                        if all_logs:
                            all_logs.write(f"==> {steps[i][0]}\n".encode() + text)
                        if not self.ui:
                            self.write(text.decode("utf-8", "replace"))
        failed = [steps[i][0] for i in sorted(done) if done[i][0]]
        if not self.ui:
            for i in sorted(done):
                if done[i][0]:
                    self.warn(f"{steps[i][0]} failed")
                elif done[i][2]:
                    self.ok(f"{steps[i][0]}  {done[i][2]}")
        return failed

# <<< bash-terminal-progress-ui


def demo():
    ui = UI("demo", "shows every part of the look", "nothing is installed")
    try:
        if ui.ui:
            ui.menu("Where to install?", [("Only for me", "in ~, no sudo", ""), ("Every user", "", "needs sudo"), ("中文名稱", "說明文字", "")])
            ui.menu("Choose what to install", [(f"Item {i}", f"about {i}", "", i % 2) for i in range(1, 13)], many=True)
            ui.line("Folder", "~/demo", lambda a: None if a[:1] in "~/" else "a full path, like ~/demo")
            ui.yes("Use colours?")
            if not ui.sure("Install?"):
                raise Quit
            ui.write("\n")
    except Quit:
        ui.write("\n  Nothing changed.\n")
        return
    except KeyboardInterrupt:
        ui.write("\n")
        raise SystemExit(130)
    def in_python(log):
        for part in ("copy", "configure"):
            print(part, file=log)
            log.run("sleep", "1")
        return "2 files"

    try:
        ui.countdown(2, lambda left: f"starting in {left}s")
        failed = ui.steps(("First step", ["sleep", "1"]), ("Second step", ["sh", "-c", r"printf '中文\t輸出\033[2J\n'; sleep 2"]), ("A Python function", in_python), ("A step that fails", ["sh", "-c", "echo its reason; false"]))
    except KeyboardInterrupt:
        ui.die("stopped")
    ui.section("Next")
    ui.row("1. Open a new terminal")
    ui.note(f"{len(failed)} failed. Full log: {ui.log}")


if __name__ == "__main__" and sys.argv[1:] == ["demo"]:
    demo()
