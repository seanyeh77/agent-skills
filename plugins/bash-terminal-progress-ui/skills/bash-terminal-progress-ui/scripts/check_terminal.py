#!/usr/bin/env python3
"""Checks that a program with a menu leaves the terminal as it was, whatever way it is left. Standard library only.

    check_terminal.py --text TEXT -- COMMAND...
    check_terminal.py --running --text TEXT -- COMMAND...
    check_terminal.py --copy FILE...

Starts COMMAND from an interactive dash in a terminal of its own, waits until TEXT is on the screen (a line that the menu draws
again, such as its title), then tries one way out after the other: q, Esc, Ctrl+C, Ctrl+D, Ctrl+\\, SIGTERM and
SIGHUP to the program alone, Ctrl+Z, and Ctrl+Z with bg before fg.
With --running, TEXT is the label of a step that is under way: the same without q, Esc and Ctrl+D.
Afterwards typing must be shown, line by line, the cursor visible, and nothing that the program started may still run.
Down presses that key many times: the terminal must never be in line mode without echo, as at a password question. After Ctrl+Z and fg the menu must be drawn again and take
an arrow key; a program that ignores Ctrl+Z in its menu is right too. dash, because it repairs nothing itself: bash hides
half of these mistakes. COMMAND really runs, once for each way: use a dry run or a HOME of its own.
What does not come within 20 seconds (--wait) counts as not coming.
At 40, 60 and 120 columns and 12 rows no line may wrap, and drawing again may not leave a second copy of TEXT.
--copy compares the template inside FILE with the current one: a copy does not get later fixes by itself.
Exit code 1 when something is wrong, 2 when it could not be checked."""
import argparse, fcntl, hashlib, os, pty, re, select, shlex, shutil, signal, struct, subprocess, sys, termios, time, traceback, unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

PROMPT = "$ "
WAIT = 20   # seconds for a text to appear; --wait
# A program of its own and no preexec_fn: Python code between fork and exec can wait for ever when other threads run.
SHELL = """import fcntl, os, signal, termios
for name in ("SIGHUP", "SIGINT", "SIGQUIT", "SIGTERM", "SIGTSTP", "SIGTTIN", "SIGTTOU", "SIGPIPE", "SIGXFSZ"):   # nohup, jobs and Python itself hand on ignored ones
    signal.signal(getattr(signal, name), signal.SIG_DFL)
fcntl.ioctl(0, termios.TIOCSCTTY, 0)
os.execvp("dash", ["dash", "-i"])"""
OLD = False, "a template without its marks: from before 1.4.0, or only a part of it. Replace it with everything from >>> to <<<"


class Session:
    def __init__(self, command, cols, rows):
        self.fd, child = pty.openpty()
        fcntl.ioctl(child, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
        env = {**os.environ, "TERM": "xterm", "LC_ALL": "C.UTF-8", "ENV": "", "PS1": PROMPT}
        env.pop("CI", None)
        self.p = subprocess.Popen([sys.executable, "-I", "-c", SHELL], stdin=child, stdout=child, stderr=child, env=env, start_new_session=True)
        os.close(child)
        self.raw, self.at, self.over = "", 0, False
        if not self.until(PROMPT):
            self.close()
            raise RuntimeError("the shell did not start: " + self.raw)
        self.type(command + "\n")
        self.until("\n")
        self.begin = self.raw.index("\n") + 1   # after the echo of the command

    def read(self, wait):
        if select.select([self.fd], [], [], wait)[0]:
            try:
                self.raw += os.read(self.fd, 65536).decode("utf-8", "replace")
            except OSError:   # nothing has this terminal open any more
                self.over = True

    def until(self, text, seconds=None):
        end = time.monotonic() + (WAIT if seconds is None else seconds)
        while text not in self.plain():
            if self.over or time.monotonic() > end:
                return False
            self.read(0.1)
        self.at = len(re.sub(r"\033\[[0-9;?]*[A-Za-z]|\r", "", self.raw)) - len(self.plain()) + self.plain().index(text) + len(text)
        return True

    def plain(self):
        return re.sub(r"\033\[[0-9;?]*[A-Za-z]|\r", "", self.raw)[self.at:]

    def rest(self, quiet=0.4):
        """reads until nothing came for QUIET seconds, or a second long: a spinner never stops"""
        end = time.monotonic() + max(1, quiet)
        while time.monotonic() < end:
            n = len(self.raw)
            self.read(quiet)
            if len(self.raw) == n:
                break
        self.at += len(self.plain())

    def type(self, keys):
        os.write(self.fd, keys.encode())

    def children(self):
        """process groups of this session other than the shell's"""
        out = subprocess.run(["ps", "-A", "-o", "pid=", "-o", "ppid=", "-o", "pgid="], capture_output=True, text=True, timeout=20).stdout
        return {int(g) for _, parent, g in map(str.split, out.splitlines()) if int(parent) == self.p.pid}

    def left(self):
        """processes of this session other than the shell"""
        found = {}
        for line in subprocess.run(["ps", "-A", "-o", "pid=", "-o", "args="], capture_output=True, text=True, timeout=20).stdout.splitlines():
            pid, args = line.split(None, 1) if len(line.split(None, 1)) == 2 else (line, "")
            try:
                if int(pid) != self.p.pid and os.getsid(int(pid)) == self.p.pid:
                    found[int(pid)] = args.strip()
            except OSError:   # ended meanwhile
                pass
        return found

    def wrong(self):
        """what the user would notice at the prompt"""
        mode = termios.tcgetattr(self.fd)[3]
        found = [] if mode & termios.ECHO else ["typing is not shown"]
        found += [] if mode & termios.ICANON else ["keys are not read line by line"]
        found += ["the cursor is hidden"] if self.raw.rfind("\033[?25l") > self.raw.rfind("\033[?25h") else []
        return found

    def close(self):
        try:
            for pid in self.left():
                try:
                    os.kill(pid, signal.SIGKILL)
                except OSError:
                    pass
        finally:
            self.p.kill()
            os.close(self.fd)   # before wait: on macOS a program ends only when its output was read or the terminal is gone
            self.p.wait(20)


class Screen:
    """what is on the screen and above it after RAW, the lines that did not fit, and the cursor sequences it does not know"""
    TOKEN = re.compile(r"\033\[([0-?]*)[ -/]*([@-~])|\033\].*?(?:\a|\033\\)|\033[()*+].|\033(.)|(.)", re.DOTALL)

    def __init__(self, raw, cols, rows):
        self.lines, self.wrapped, self.unknown = [[]], [], set()
        x = y = top = 0
        saved = 0, 0
        for m in self.TOKEN.finditer(raw):
            numbers, code, short, c = m.groups()
            values = [int(n) for n in (numbers or "").split(";") if n.isdigit()]
            n = max(values[0] if values else 1, 1)
            code = code or {"7": "s", "8": "u", "M": "A"}.get(short, "")
            if c == "\r":
                x = 0
            elif c == "\b":
                x = max(x - 1, 0)
            elif c == "\t":
                x = min((x // 8 + 1) * 8, cols - 1)
            elif c == "\n" or (c and c.isprintable()):
                size = 0 if c == "\n" or unicodedata.combining(c) else 2 if unicodedata.east_asian_width(c) in "WF" else 1
                if c != "\n" and x + size > cols:
                    self.wrapped.append("".join(self.lines[y]))
                    x, y = 0, y + 1
                elif c == "\n":
                    y += 1
                self.reach(y)
                top = max(top, len(self.lines) - rows)
                if size:
                    line = self.lines[y]
                    line += [" "] * (x - len(line))
                    line[x:x + size] = [c] + [""] * (size - 1)
                    x += size
            elif code in ("A", "F"):
                y = max(y - n, top)
            elif code in ("B", "E"):
                y = min(y + n, top + rows - 1)
            elif code == "C":
                x = min(x + n, cols - 1)
            elif code == "D":
                x = max(x - n, 0)
            elif code == "G":
                x = min(n, cols) - 1
            elif code == "d":
                y = top + min(n, rows) - 1
            elif code in ("H", "f"):
                y, x = top + min(n, rows) - 1, min(values[1] if len(values) > 1 else 1, cols) - 1
            elif code == "s":
                saved = y - top, x
            elif code == "u":
                y, x = top + saved[0], saved[1]
            elif code == "K":
                how = values[0] if values else 0
                line = self.lines[y]
                self.lines[y] = line[:x] if how == 0 else [] if how == 2 else [" "] * (x + 1) + line[x + 1:]
            elif code == "J" and (values or [0])[0] in (0, 2, 3):
                all_of_it = bool(values and values[0])
                self.lines[y] = [] if all_of_it else self.lines[y][:x]
                for i in range(top if all_of_it else y + 1, len(self.lines)):
                    self.lines[i] = []
            elif code and code not in "mhlnrqtcp":
                self.unknown.add(code)
            if code in ("E", "F"):
                x = 0
            self.reach(y)

    def reach(self, y):
        self.lines += [[] for _ in range(y + 1 - len(self.lines))]

    def count(self, text):
        return sum("".join(line).count(text) for line in self.lines)


def layout(command, text, cols, rows=12):
    """what is wrong with the drawing at this width; None when it cannot be told"""
    while sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text) > cols - 16:
        text = text[:-1]   # a title that does not fit is cut
    s = Session(command, cols, rows)
    try:
        if not s.until(text):
            return ["not drawn, or cut too short to show " + repr(text)]
        s.rest()
        before = Screen(s.raw[s.begin:], cols, rows).count(text)
        for _ in range(5):
            s.type("\033[B")
            s.read(0.3)
        s.rest()
        after = Screen(s.raw[s.begin:], cols, rows)
        if after.unknown:
            return None
        found = ["a line wraps: " + after.wrapped[0].strip()] if after.wrapped else []
        return found + (["drawing again leaves copies"] if after.count(text) > before else [])
    finally:
        s.close()


def copied(file):
    """(is current, what to say) about the template inside FILE; None when it holds none"""
    here = Path(__file__).resolve().parents[1] / "templates"
    try:
        text = Path(file).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    found = block(text)
    if not found:
        return OLD if all(x in text for x in ("ui_start() {", "keys_on() {")) or all(x in text for x in ("class UI:", "def _foreground")) else None
    name, digest = found
    known = [line.split() for line in (here / "versions").read_text().splitlines() if line.split()[1:2] == [name]]
    if not known:
        return False, f"no released template is called {name}"
    now = known[-1][0]
    if digest == known[-1][2]:
        return True, f"template {name} {now}: current"
    old = [version for version, _, d in known if d == digest]
    return False, f"template {name} " + (f"{old[0]}: replace it with {now}" if old else f"was changed by hand, or is not one of the released ones (current: {now})")


def block(text):
    """(name, hash) of the template between its two marks"""
    m = re.search(r"^# >>> bash-terminal-progress-ui (\S+).*?\n(.*?)^# <<< bash-terminal-progress-ui", text, re.DOTALL | re.MULTILINE)
    return m and (m[1], hashlib.sha256("\n".join(map(str.rstrip, m[2].strip().splitlines())).encode()).hexdigest()[:16])


def leave(command, text, how, cols, rows):
    """problems of one way out; None when TEXT did not appear or the program was over too soon"""
    s = Session(command, cols, rows)
    try:
        if not s.until(text):
            return None
        s.rest()
        if not s.children():
            return None
        if how.startswith("SIG"):
            for g in s.children():
                os.kill(g, getattr(signal, how))   # the program alone, as "kill PID" does
        else:
            s.type({"q": "q", "Esc": "\033", "Ctrl+C": "\003", "Ctrl+D": "\004", "Ctrl+\\": "\034", "Ctrl+Z": "\032", "bg, fg": "\032", "Down": ""}[how])
        if how not in ("Ctrl+Z", "bg, fg", "Down"):
            if s.until(PROMPT):   # a busy computer needs more than 5 seconds; only a program that hangs costs the whole time
                end = time.monotonic() + 10
                while s.left() and time.monotonic() < end:
                    time.sleep(0.1)
                return s.wrong() + ["still running: " + args[:60] for args in s.left().values()]
            return ["the program did not end"]
        if how == "Down":
            hidden, end = False, time.monotonic() + 1.5
            for n in range(100000):
                if time.monotonic() > end:
                    break
                if n % 200 == 0:
                    s.type("\033[B")
                    s.read(0)
                mode = termios.tcgetattr(s.fd)[3]
                hidden |= bool(mode & termios.ICANON and not mode & termios.ECHO)
                time.sleep(0.0002)
            return ["looks like a password question (line mode without echo): Ghostty draws a lock"] if hidden else []
        found = []
        if s.until(PROMPT, 5):   # it stopped
            found += ["when stopped: " + x for x in s.wrong()]
            if how == "bg, fg":   # what is typed for the shell must not be read by the program in the background
                s.type("bg\n")
                s.rest()
                s.type("sleep 1.5\n")   # the shell does not read now: a program that does gets the lines, and is stopped for it
                time.sleep(0.3)
                s.type(":\n:\n")
                end = time.monotonic() + 2
                while time.monotonic() < end:
                    s.read(0.1)
                s.rest()
            s.type("fg\n")
            if not s.until(text):
                found.append("after fg: the menu is not drawn again")
        s.rest()
        s.type("\033[B")
        if not s.until(text):
            found.append("afterwards an arrow key does nothing")
        elif "^[[B" in s.raw:
            found.append("afterwards an arrow key is printed")
        return found
    finally:
        s.close()


def main():
    global WAIT
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--text", help="text that the menu draws each time, such as its title")
    p.add_argument("--running", action="store_true", help="TEXT is a step that runs, not a menu")
    p.add_argument("--cols", type=int, default=80)
    p.add_argument("--rows", type=int, default=24)
    p.add_argument("--wait", type=float, default=WAIT, metavar="SECONDS", help="how long a text may take to appear (default: 20)")
    p.add_argument("--copy", nargs="+", metavar="FILE", help="only compare the template inside FILE with the current one")
    p.add_argument("command", nargs="*")
    a = p.parse_args()
    WAIT = a.wait
    if a.copy:
        notes = [copied(f) for f in a.copy]
        for file, note in zip(a.copy, notes):
            print(f"{file}: {note[1] if note else 'cannot check: no template in it'}")
        sys.exit(2 if None in notes else 0 if all(n[0] for n in notes) else 1)
    if not a.text or not a.command:
        p.error("--text and a command, or --copy")
    if not shutil.which("dash"):
        print("cannot check: dash is not installed", file=sys.stderr)
        sys.exit(2)
    ways = ["q", "Esc", "Ctrl+C", "Ctrl+D", "Ctrl+\\", "SIGTERM", "SIGHUP", "Ctrl+Z", "bg, fg", "Down"]
    if a.running:
        ways = [w for w in ways if w not in ("q", "Esc", "Ctrl+D")]
    with ThreadPoolExecutor(8) as pool:
        widths = {cols: pool.submit(layout, shlex.join(a.command), a.text, cols) for cols in (40, 60, 120)}
        results = list(pool.map(lambda w: leave(shlex.join(a.command), a.text, w, a.cols, a.rows), ways))
    ways += [f"{cols} cols" for cols in widths]
    results += [None if None in results else w.result() for w in widths.values()]
    for way, found in zip(ways, results):
        print(f"{way:<8} " + (("cannot check: it moves the cursor in a way that this check does not know" if "cols" in way and None not in results[:-3] else
                                 "cannot check: the text did not appear, or the program ended by itself") if found is None else "; ".join(found) or "ok"))
    files = [Path(c) for c in a.command if os.path.isfile(c)]   # not Path.is_file: it raises for a long argument
    files += [f.parent / name for f in files for name in ("ui.sh", "ui.py", "form.py") if (f.parent / name).is_file()]   # sourced or imported
    for file in dict.fromkeys(f.resolve() for f in files):
        if note := copied(file):
            print(f"{file.name}: {note[1]}")
    sys.exit(2 if None in results else 1 if any(results) else 0)


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, subprocess.TimeoutExpired):
        traceback.print_exc()
        print("cannot check: see above", file=sys.stderr)
        sys.exit(2)
