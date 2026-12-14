#!/usr/bin/env python3
"""python3 test_wait_guard.py: the two waits that do not return are refused, ordinary commands are not."""
import json, os, subprocess, sys, unittest

HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "wait_guard.py")


def ask(command, tool="Bash", **env):
    r = subprocess.run([sys.executable, HOOK], input=json.dumps({"tool_name": tool, "tool_input": {"command": command}}),
                       capture_output=True, text=True, env={**os.environ, **env})
    assert r.returncode == 0, r.stderr
    return r.stdout


class Guard(unittest.TestCase):
    def test_refused(self):
        for c in ("timeout 590 tail -f -n +1 $M/smoke.log 2>/dev/null | grep -m1 -E '^exit' ; grep -c PASS $M/smoke.log",
                  "tail -F log | grep -q done",
                  "while pgrep -f smoke.sh >/dev/null; do sleep 5; done; tail -3 log",
                  "until ! pgrep -af 'manage.py test'; do sleep 2; done"):
            out = json.loads(ask(c))["hookSpecificOutput"]
            self.assertEqual(out["permissionDecision"], "deny", c)
            self.assertIn("bg.sh wait", out["permissionDecisionReason"])

    def test_left_alone(self):
        for c in ("tail -n 20 log | grep -m1 FAIL", "tail -f log", "grep -q done log && tail -5 log", "pgrep -f gunicorn",
                  "tail --pid=123 -f /dev/null; tail -f x | grep -m1 y", "while kill -0 $pid 2>/dev/null; do sleep 1; done",
                  "git log --oneline | grep -m1 fix", ""):
            self.assertEqual(ask(c), "", c)
        self.assertEqual(ask("tail -f log | grep -q done", tool="Read"), "")
        self.assertEqual(ask("tail -f log | grep -q done", LEAN_DEV_FLOW_WAIT="off"), "")
        r = subprocess.run([sys.executable, HOOK], input="not json", capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout), (0, ""))


if __name__ == "__main__":
    unittest.main()
