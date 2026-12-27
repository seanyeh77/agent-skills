#!/usr/bin/env python3
"""Checks that a program with a menu leaves the terminal as it was, whatever way it is left. Standard library only.

    check_terminal.py --text TEXT -- COMMAND...
    check_terminal.py --running --text TEXT -- COMMAND...

Starts COMMAND from an interactive dash in a terminal of its own, waits until TEXT is on the screen (a line that the menu draws
again, such as its title), then tries one way out after the other: q, Esc, Ctrl+C, Ctrl+D, Ctrl+\\, SIGTERM and
SIGHUP to the program alone, Ctrl+Z, and Ctrl+Z with bg before fg.
With --running, TEXT is the label of a step that is under way: the same without q, Esc and Ctrl+D.
Afterwards typing must be shown, line by line, the cursor visible, and nothing that the program started may still run.
Down presses that key many times: the terminal must never be in line mode without echo, as at a password question. After Ctrl+Z and fg the menu must be drawn again and take
an arrow key; a program that ignores Ctrl+Z in its menu is right too. dash, because it repairs nothing itself: bash hides
half of these mistakes. COMMAND really runs, once for each way: use a dry run or a HOME of its own.
Exit code 1 when something is wrong, 2 when it could not be checked."""
import argparse, fcntl, os, pty, re, select, shlex, shutil, signal, struct, subprocess, sys, termios, time
from concurrent.futures import ThreadPoolExecutor

PROMPT = "$ "


class Session:
    def __init__(self, command, cols, rows):
        self.fd, child = pty.openpty()
        fcntl.ioctl(child, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
        env = {**os.environ, "TERM": "xterm", "LC_ALL": "C.UTF-8", "ENV": "", "PS1": PROMPT}
        env.pop("CI", None)
        self.p = subprocess.Popen(["dash", "-i"], stdin=child, stdout=child, stderr=child, env=env, start_new_session=True,
                                  preexec_fn=self.start)
        os.close(child)
        self.raw, self.at = "", 0
        self.until(PROMPT)
        self.type(command + "\n")
        self.until("\n")

    @staticmethod
    def start():
        for name in ("SIGHUP", "SIGINT", "SIGQUIT", "SIGTERM", "SIGTSTP", "SIGTTIN", "SIGTTOU"):   # nohup and jobs hand on ignored ones
            signal.signal(getattr(signal, name), signal.SIG_DFL)
        fcntl.ioctl(0, termios.TIOCSCTTY, 0)

    def read(self, wait):
        if select.select([self.fd], [], [], wait)[0]:
            try:
                self.raw += os.read(self.fd, 65536).decode("utf-8", "replace")
            except OSError:
                pass

    def until(self, text, seconds=20):
        end = time.monotonic() + seconds
        while text not in self.plain():
            if time.monotonic() > end:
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
        out = subprocess.run(["ps", "-A", "-o", "pid=,ppid=,pgid="], capture_output=True, text=True).stdout
        return {int(g) for _, parent, g in map(str.split, out.splitlines()) if int(parent) == self.p.pid}

    def left(self):
        """processes of this session other than the shell"""
        found = {}
        for line in subprocess.run(["ps", "-A", "-o", "pid=", "-o", "args="], capture_output=True, text=True).stdout.splitlines():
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
        for pid in self.left():
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
        self.p.kill()
        self.p.wait()
        os.close(self.fd)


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
            if s.until(PROMPT, 5):
                end = time.monotonic() + 2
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
        if s.until(PROMPT, 2):   # it stopped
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
            if not s.until(text, 3):
                found.append("after fg: the menu is not drawn again")
        s.rest()
        s.type("\033[B")
        if not s.until(text, 3):
            found.append("afterwards an arrow key does nothing")
        elif "^[[B" in s.raw:
            found.append("afterwards an arrow key is printed")
        return found
    finally:
        s.close()


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--text", required=True, help="text that the menu draws each time, such as its title")
    p.add_argument("--running", action="store_true", help="TEXT is a step that runs, not a menu")
    p.add_argument("--cols", type=int, default=80)
    p.add_argument("--rows", type=int, default=24)
    p.add_argument("command", nargs="+")
    a = p.parse_args()
    if not shutil.which("dash"):
        print("cannot check: dash is not installed", file=sys.stderr)
        sys.exit(2)
    ways = ["q", "Esc", "Ctrl+C", "Ctrl+D", "Ctrl+\\", "SIGTERM", "SIGHUP", "Ctrl+Z", "bg, fg", "Down"]
    if a.running:
        ways = [w for w in ways if w not in ("q", "Esc", "Ctrl+D")]
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(lambda w: leave(shlex.join(a.command), a.text, w, a.cols, a.rows), ways))
    for way, found in zip(ways, results):
        print(f"{way:<8} " + ("cannot check: the text did not appear, or the program ended by itself" if found is None else "; ".join(found) or "ok"))
    sys.exit(2 if None in results else 1 if any(results) else 0)


if __name__ == "__main__":
    main()
