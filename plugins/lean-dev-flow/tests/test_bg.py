#!/usr/bin/env python3
# reads: skills/lean-dev-flow/scripts/bg.sh
# waits
"""python3 test_bg.py: bg.sh returns when the command ends, not when a time is up."""
import os, subprocess, tempfile, time, unittest
os.environ["LEAN_DEV_FLOW_LOG"] = "off"   # the hooks run by these tests do not count as real use

BG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills", "lean-dev-flow", "scripts", "bg.sh")


class Bg(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)

    def sh(self, *args):
        r = subprocess.run(["bash", BG, *args], env={**os.environ, "BG_DIR": self.dir.name}, capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr

    def test_wait_returns_at_the_end_with_the_status(self):
        self.sh("run", "a", "bash", "-c", "echo one; sleep 1; echo FAIL two; exit 3")
        t = time.monotonic()
        rc, out = self.sh("wait", "a", "60")
        self.assertEqual(rc, 3, out)
        self.assertLess(time.monotonic() - t, 10)
        self.assertIn("FAIL two", out)
        self.assertIn("ended rc=3", out)

    def test_the_command_can_be_interrupted(self):
        # a plain & in a script starts it with SIGINT and SIGQUIT ignored: a test that interrupts something fails there only
        self.sh("run", "s", "grep", "SigIgn", "/proc/self/status")
        rc, out = self.sh("wait", "s", "20")
        self.assertEqual((rc, int(out.split("SigIgn:")[1].split()[0], 16) & 0b110), (0, 0), out)

    def test_still_running_and_killed(self):
        self.sh("run", "b", "sleep", "30")
        self.assertEqual(self.sh("run", "b", "true")[0], 2)          # the same name while it runs
        rc, out = self.sh("wait", "b", "1")
        self.assertEqual((rc, "still running" in out), (75, True), out)
        with open(self.dir.name + "/b.pid") as f:
            os.killpg(int(f.read()), 9)                              # both at once: one that outlives its command writes a status
        rc, out = self.sh("wait", "b", "5")
        self.assertEqual(rc, 1, out)
        self.assertIn("killed", out)

    def test_a_wait_ends_before_the_cache_of_an_agent_does(self):
        with open(BG) as f:
            text = f.read()
        self.assertTrue("110" in text and "240" in text)           # run below with 2 and 4 seconds for them
        short = self.dir.name + "/bg.sh"
        with open(short, "w") as f:
            f.write(text.replace("240", "4").replace("110", "2"))
        self.sh("run", "c", "sleep", "20")
        for args, least, most in (((), 0.9, 3.5), (("900",), 2.9, 6)):
            t = time.monotonic()
            r = subprocess.run(["bash", short, "wait", "c", *args], env={**os.environ, "BG_DIR": self.dir.name}, capture_output=True, text=True)
            self.assertEqual(r.returncode, 75, r.stdout)
            self.assertTrue(least <= time.monotonic() - t <= most, args)
        with open(self.dir.name + "/c.pid") as f:
            subprocess.run(["pkill", "-P", f.read().strip()])
        self.assertIn("ended rc=", self.sh("wait", "c", "20")[1])   # its status is written: nothing writes here while the folder is removed

    def test_wrong_input(self):
        for args in ((), ("wait", "nosuch"), ("run", "../x", "true"), ("run", "a")):
            self.assertEqual(self.sh(*args)[0], 2, args)


if __name__ == "__main__":
    unittest.main()
