#!/usr/bin/env python3
"""python3 test_smoke_example.py: the smoke example in faster-checks.md, run as it is printed, with a pretend docker."""
import os, re, signal, subprocess, tempfile, time, unittest

DOC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills", "lean-dev-flow", "references", "faster-checks.md")
# What is up is a file. Like the real one, `down` takes a moment and a stop signal ends it, also when its parent ignores that.
DOCKER = """#!/usr/bin/env python3
import os, signal, sys, time
up, a = os.path.join(os.path.dirname(__file__), "up"), sys.argv[1:]
signal.signal(signal.SIGTERM, lambda *_: os._exit(1))
if a[0] == "ps":
    print("c0ffee" if os.path.exists(up) else "", end="")
elif a[0] == "compose" and a[5] == "up":
    open(up, "w").close()
    sys.exit(os.environ.get("UP_FAILS") and 1)
elif a[0] == "compose" and a[5] == "down":
    open(up + ".down", "w").close()
    time.sleep(0.6)
    os.remove(up)
elif a[0] == "compose" and a[5] == "port":
    print("127.0.0.1:1")
"""


class SmokeExample(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        for name, text in (("docker", DOCKER), ("curl", "#!/bin/sh\necho hello\n")):
            with open(os.path.join(self.dir, name), "w") as f:
                f.write(text)
            os.chmod(f.name, 0o755)
        with open(DOC, encoding="utf-8") as f:
            self.text = re.search(r"```bash\n(#!/usr/bin/env bash\n.*?)```", f.read(), re.S)[1]

    def start(self, *edits, **env):
        text = self.text
        for old, new in edits:
            self.assertIn(old, text)
            text = text.replace(old, new)
        script = os.path.join(self.dir, "smoke.sh")
        with open(script, "w", encoding="utf-8") as f:
            f.write(text)
        env = {**{k: v for k, v in os.environ.items() if k != "SMOKE_TIMED"}, **env, "PATH": self.dir + ":" + os.environ["PATH"]}
        p = subprocess.Popen(["bash", script], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True)
        self.addCleanup(p.stdout.close)
        return p

    def there(self, name):
        return os.path.exists(os.path.join(self.dir, name))

    def end(self, p, code, last, left=False):
        try:
            out = p.communicate(timeout=12)[0]
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            raise
        self.assertEqual((p.returncode, self.there("up")), (code, left), out)
        self.assertIn(last, out.splitlines()[-1])

    def test_passes_and_says_so_last(self):
        self.end(self.start(), 0, "ok: 2 項")

    def test_a_failed_check_too_few_checks_and_an_early_end_fail(self):
        self.end(self.start(('has / "hello"\ndc', 'has / "bye"\ndc')), 1, "失敗 1 項")
        self.end(self.start(("AT_LEAST=2", "AT_LEAST=3")), 1, "跑了 2 項（最少 3）")
        self.end(self.start(("dc restart web", "exit 0"), ("AT_LEAST=2", "AT_LEAST=1")), 1, "跑到最後：no")

    def test_a_start_that_fails_is_taken_down(self):
        self.end(self.start(UP_FAILS="1"), 1, "跑了 0 項")

    def test_something_left_or_no_docker_fails(self):
        self.end(self.start(("dc down", "true")), 1, "沒拆掉的：c0ffee", left=True)
        os.remove(os.path.join(self.dir, "up"))
        self.end(self.start(('rest=$(left)', 'rest=$(PATH=/none; left 2>/dev/null)')), 1, "docker 沒有回答")

    def test_the_time_limit(self):
        self.end(self.start(("dc restart web", "sleep 20"), ("LIMIT_S=600", "LIMIT_S=2")), 124, "跑到最後：no")

    def stop_at(self, p, name, sig):
        end = time.monotonic() + 8
        while not self.there(name) and time.monotonic() < end:
            time.sleep(0.02)
        os.killpg(p.pid, sig)

    def test_stopped_while_it_runs_and_again_in_the_clean_up(self):
        for sig in (signal.SIGTERM, signal.SIGINT):
            with self.subTest(sig=sig):
                p = self.start(("dc restart web", "sleep 20"))
                self.stop_at(p, "up", sig)
                self.stop_at(p, "up.down", sig)
                self.end(p, 1, "沒拆掉的：無")
                os.remove(os.path.join(self.dir, "up.down"))

    def test_a_first_stop_signal_in_the_clean_up_does_not_break_it(self):
        p = self.start()
        self.stop_at(p, "up.down", signal.SIGTERM)
        self.end(p, 0, "ok: 2 項")


if __name__ == "__main__":
    unittest.main()
