#!/usr/bin/env python3
# reads: skills/lean-dev-flow/references/smoke.md
# waits
"""python3 test_smoke_example.py: the smoke example in smoke.md, run as it is printed, with a pretend docker."""
import os, re, signal, subprocess, tempfile, time, unittest

DOC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills", "lean-dev-flow", "references", "smoke.md")
# What is there is a file per kind, with the project in it. Like the real one, `down` takes a moment, keeps the volumes
# without -v, and is ended by a stop signal, also when its parent ignores that. BREAK names the command that fails,
# HANG the one that does not answer.
DOCKER = """#!/usr/bin/env python3
import os, signal, sys, time
here, a, broken = os.path.dirname(__file__), sys.argv[1:], os.environ.get("BREAK", "")
kinds = {"ps": "container", "network": "network", "volume": "volume"}
signal.signal(signal.SIGTERM, lambda *_: os._exit(1))
if os.environ.get("HANG") in (a[0], a[-3]):
    time.sleep(40)
if a[0] in kinds:
    there = os.path.join(here, kinds[a[0]])
    if a[-1] == "label=com.docker.compose.project=" + (open(there).read() if os.path.exists(there) else ""):
        print("left-" + kinds[a[0]])
    sys.exit(broken == a[0])
project, do = a[2], a[5]
if do == "up":
    for kind in kinds.values():
        with open(os.path.join(here, kind), "w") as f:
            f.write(project)
elif do == "down":
    open(os.path.join(here, "down"), "w").close()
    time.sleep(0.6)
    for kind in kinds.values():
        there = os.path.join(here, kind)
        if kind != os.environ.get("KEEP") and (kind != "volume" or "-v" in a) and os.path.exists(there) and open(there).read() == project:
            os.remove(there)
elif do == "restart":
    open(os.path.join(here, "restarted"), "w").close()
elif do in ("port", "logs"):
    print({"port": "127.0.0.1:1", "logs": "why it failed"}[do])
sys.exit(broken == do)
"""
CURL = """#!/bin/sh
cd "$(dirname "$0")"
case "${WEB:-}" in
  never) exit 7 ;;
  late) [ -e asked ] || { touch asked; exit 7; } ;;
  not-again) [ ! -e restarted ] || exit 7 ;;
esac
echo hello
"""
AFTER = 'dc restart web\n'      # the step that the tests replace


class SmokeExample(unittest.TestCase):
    def setUp(self):
        with open(DOC, encoding="utf-8") as f:
            self.text = re.search(r"```bash\n(#!/usr/bin/env bash\n.*?)```", f.read(), re.S)[1]

    # Under nohup or bg.sh some stop signals are ignored from the start, and bash cannot trap those: hence preexec_fn.
    def start(self, *edits, args=(), **env):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        text = self.text
        for old, new in edits:
            self.assertIn(old, text)
            text = text.replace(old, new)
        for name, content in (("docker", DOCKER), ("curl", CURL), ("smoke.sh", text)):
            with open(os.path.join(tmp.name, name), "w", encoding="utf-8") as f:
                f.write(content)
            os.chmod(f.name, 0o755)
        p = subprocess.Popen(["bash", "smoke.sh", *args], cwd=tmp.name, env={**os.environ, **env, "PATH": tmp.name + ":" + os.environ["PATH"]},
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True,
                             preexec_fn=lambda: [signal.signal(s, signal.SIG_DFL) for s in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)])
        self.addCleanup(p.stdout.close)
        p.dir = tmp.name
        return p

    def there(self, p, name):
        return os.path.exists(os.path.join(p.dir, name))

    def each(self, *runs):
        """They are started already, so they run at the same time."""
        for p, *want in runs:
            with self.subTest(want=want):
                self.end(p, *want)

    def end(self, p, code, last, left=()):
        try:
            out = p.communicate(timeout=20)[0]
        except subprocess.TimeoutExpired:
            p.terminate()                       # it passes this on to what it started
            p.communicate(timeout=20)
            raise
        self.assertEqual((p.returncode, [k for k in ("container", "network", "volume") if self.there(p, k)]), (code, list(left)), out)
        self.assertIn(last, out.splitlines()[-1])
        return out

    def stop_at(self, p, name, sig):
        end = time.monotonic() + 15
        while not self.there(p, name):
            if time.monotonic() > end:
                p.terminate()
                p.communicate(timeout=60)
                self.fail(name + " did not come")
            time.sleep(0.02)
        os.killpg(p.pid, sig)

    def test_passes_and_says_so_last(self):
        self.assertNotIn("why it failed", self.end(self.start(), 0, "ok: 2 項"))

    def test_a_web_page_that_comes_late_is_asked_again(self):
        self.end(self.start(WEB="late"), 0, "ok: 2 項")

    def test_its_arguments_reach_the_steps_and_never_name_the_project(self):
        p = self.start((AFTER, 'echo "args: $*"\n'), args=("only", "someone-elses"), KEEP="network")
        self.assertIn("args: only someone-elses\n", self.end(p, 1, "left-network", ["network"]))
        with open(os.path.join(p.dir, "network")) as f:
            self.assertRegex(f.read(), r"^myapp-smoke-\d+$")

    def test_a_clean_up_that_hangs_ends_too(self):
        self.end(self.start(("-k 5 60", "-k 5 1"), HANG="down"), 1, "left-volume", ["container", "network", "volume"])

    def test_a_check_that_fails(self):
        out = self.end(self.start(("soon 10", "soon 1"), WEB="never"), 1, "失敗 2 項")
        self.assertIn("why it failed", out)

    def test_what_is_wrong_is_no_pass(self):
        self.each((self.start(("soon 10", "soon 1"), WEB="not-again"), 1, "失敗 1 項"),
                  (self.start(("AT_LEAST=2", "AT_LEAST=3")), 1, "跑了 2 項（最少 3）"),
                  (self.start((AFTER, "exit 0\n"), ("AT_LEAST=2", "AT_LEAST=1")), 1, "跑到最後：no"),
                  (self.start(BREAK="up"), 1, "跑了 0 項"),
                  (self.start(BREAK="restart"), 1, "跑了 1 項"),
                  (self.start((AFTER, "false\n"), BREAK="logs"), 1, "沒拆掉的：無"))

    def test_something_left_fails(self):
        self.each(*[(self.start(KEEP=kind), 1, "沒拆掉的：left-" + kind, [kind]) for kind in ("container", "network", "volume")])

    def test_no_answer_fails(self):
        self.each((self.start(("-k 5 10", "-k 5 1"), HANG="ps"), 1, "docker 沒有回答"),
                  (self.start(BREAK="ps", KEEP="network"), 1, "沒拆掉的：docker 沒有回答", ["network"]),   # and it asks no more
                  *[(self.start(BREAK=kind), 1, "docker 沒有回答") for kind in ("ps", "network", "volume")])

    def test_each_run_has_its_own_project(self):
        names = set()
        for p in [self.start(KEEP="network") for _ in range(2)]:
            self.end(p, 1, "left-network", ["network"])
            with open(os.path.join(p.dir, "network")) as f:
                names.add(f.read())
        self.assertEqual(len(names), 2, names)

    def test_the_time_limit(self):
        ignores = "bash -c 'trap \"\" TERM; exec sleep 40' >/dev/null 2>&1\n"
        killed = (AFTER, ignores), ("LIMIT_S=600", "LIMIT_S=3"), ("-k 90", "-k 1"), ("-k 5 10", "-k 5 1")
        self.each((self.start((AFTER, "sleep 40\n"), ("LIMIT_S=600", "LIMIT_S=3")), 124, "跑到最後：no"),
                  (self.start(*killed), 137, "被強制結束（不理停止訊號，或記憶體不足），沒拆掉的：無"),
                  (self.start(*killed, KEEP="network"), 137, "沒拆掉的：left-network", ["network"]),
                  (self.start(*killed, HANG="ps"), 137, "沒拆掉的：docker 沒有回答"))

    def test_stopped_while_it_runs_and_again_in_the_clean_up(self):
        runs = [(sig, self.start((AFTER, "bash -c 'touch hanging; exec sleep 40'\n"))) for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)]
        for sig, p in runs:
            self.stop_at(p, "hanging", sig)
            self.stop_at(p, "down", sig)
        self.each(*[(p, 1, "沒拆掉的：無") for _, p in runs])

    def test_a_stop_signal_after_the_forced_end(self):
        edits = ((AFTER, "bash -c 'trap \"\" TERM; exec sleep 40' >/dev/null 2>&1\n"), ("LIMIT_S=600", "LIMIT_S=3"), ("-k 90", "-k 1"),
                 ("    timeout -k 5 10 docker", "    touch asking; sleep 0.6; timeout -k 5 10 docker"))
        runs = [(sig, self.start(*edits, KEEP="network")) for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)]
        for sig, p in runs:
            self.stop_at(p, "asking", sig)
        self.each(*[(p, 137, "沒拆掉的：left-network", ["network"]) for _, p in runs])

    def test_a_first_stop_signal_in_the_clean_up_does_not_break_it(self):
        p = self.start()
        self.stop_at(p, "down", signal.SIGTERM)
        self.end(p, 0, "ok: 2 項")

    def test_the_inner_one_cleans_up_at_every_stop_signal(self):
        self.each(*[(self.start((AFTER, "kill -%s $$\n" % sig)), 1, "跑到最後：no") for sig in ("INT", "TERM", "HUP")])


if __name__ == "__main__":
    unittest.main()
