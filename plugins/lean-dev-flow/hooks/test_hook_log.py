#!/usr/bin/env python3
"""hook_log.py: a hook that says something adds one line (time, hook, kind, session); its answer is unchanged."""
import json, os, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))


class HookLog(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.log = os.path.join(self.dir.name, "hooks.log")

    def tearDown(self):
        self.dir.cleanup()

    def run_hook(self, hook, call, log=None):
        r = subprocess.run([sys.executable, os.path.join(HERE, hook)], input=json.dumps(call), capture_output=True,
                           text=True, env={**os.environ, "LEAN_DEV_FLOW_LOG": log or self.log, "TMPDIR": self.dir.name})
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def lines(self):
        if not os.path.exists(self.log):
            return []
        with open(self.log) as f:
            return [l.split() for l in f]

    def test_refusal_is_logged_and_passed_through(self):
        out = self.run_hook("wait_guard.py", {"tool_name": "Bash", "session_id": "s-1", "tool_input": {"command": "sleep 9 &"}})
        self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "deny")
        (line,) = self.lines()
        self.assertEqual(line[1:], ["wait_guard", "deny", "s-1"])
        self.assertRegex(line[0], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")

    def test_silent_hook_writes_nothing(self):
        out = self.run_hook("wait_guard.py", {"tool_name": "Bash", "session_id": "s-1", "tool_input": {"command": "ls"}})
        self.assertEqual(out, "")
        self.assertEqual(self.lines(), [])

    def test_block_and_odd_session(self):
        msg = "## 需要你決定：1 件\n**1. 用 `foo_bar` 和 `baz_qux` 還是 `x_y`？**\n"
        out = self.run_hook("plain_ask.py", {"session_id": "a b/../c", "last_assistant_message": msg})
        self.assertEqual(json.loads(out)["decision"], "block")
        self.assertEqual(self.lines()[0][1:], ["plain_ask", "block", "abc"])

    def test_off_and_unwritable(self):
        call = {"tool_name": "Bash", "session_id": "s", "tool_input": {"command": "sleep 9 &"}}
        self.assertIn("deny", self.run_hook("wait_guard.py", call, log="off"))
        self.assertIn("deny", self.run_hook("wait_guard.py", call, log=os.path.join(self.dir.name, "no", "such", "x.log")))
        self.assertEqual(self.lines(), [])

    def test_relative_path_writes_nothing(self):
        call = {"tool_name": "Bash", "session_id": "s", "tool_input": {"command": "sleep 9 &"}}
        r = subprocess.run([sys.executable, os.path.join(HERE, "wait_guard.py")], input=json.dumps(call), capture_output=True,
                           text=True, cwd=self.dir.name, env={**os.environ, "LEAN_DEV_FLOW_LOG": "x.log"})
        self.assertIn("deny", r.stdout)
        self.assertEqual(os.listdir(self.dir.name), [])

    def test_big_log_keeps_the_newer_half(self):
        with open(self.log, "w") as f:
            f.write("".join("2026-01-01T00:00:00Z old deny %07d\n" % i for i in range(40000)))
        self.run_hook("wait_guard.py", {"tool_name": "Bash", "session_id": "new", "tool_input": {"command": "sleep 9 &"}})
        rows = self.lines()
        self.assertEqual((len(rows), rows[0][3], rows[-1][3]), (20001, "0020000", "new"))
        self.assertEqual(sorted(os.listdir(self.dir.name)), ["hooks.log"])

    def test_a_linked_log_is_left_alone(self):
        target = os.path.join(self.dir.name, "elsewhere")
        with open(target, "w") as f:
            f.write("x" * 1_100_000)
        os.symlink(target, self.log)
        self.run_hook("wait_guard.py", {"tool_name": "Bash", "session_id": "s", "tool_input": {"command": "sleep 9 &"}})
        self.assertEqual(os.path.getsize(target), 1_100_000)
        self.assertTrue(os.path.islink(self.log))
        self.assertEqual(sorted(os.listdir(self.dir.name)), ["elsewhere", "hooks.log"])

    def test_bad_input_still_exits_zero(self):
        r = subprocess.run([sys.executable, os.path.join(HERE, "wait_guard.py")], input="not json", capture_output=True,
                           text=True, env={**os.environ, "LEAN_DEV_FLOW_LOG": self.log})
        self.assertEqual((r.returncode, r.stdout), (0, ""))


if __name__ == "__main__":
    unittest.main()
