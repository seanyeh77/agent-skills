#!/usr/bin/env python3
"""python3 test_rule.py: the hook as Claude Code calls it."""
import json, os, subprocess, sys, unittest

HOOKS = os.path.dirname(os.path.abspath(__file__))


def run(env=None):
    with open(os.path.join(HOOKS, "hooks.json")) as f:
        command = json.load(f)["hooks"]["SessionStart"][0]["hooks"][0]["command"]
    e = {k: v for k, v in os.environ.items() if k != "NOTIFY_WHEN_NEEDED"}
    e.update(CLAUDE_PLUGIN_ROOT=os.path.dirname(HOOKS), **(env or {}))
    r = subprocess.run(["sh", "-c", command], input='{"hook_event_name":"SessionStart","source":"compact"}',
                       capture_output=True, text=True, env=e, timeout=10)
    return r.returncode, r.stdout


class Rule(unittest.TestCase):
    def test_gives_the_rule(self):
        code, out = run()
        self.assertEqual(code, 0)
        said = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(said["hookEventName"], "SessionStart")
        self.assertIn("PushNotification", said["additionalContext"])
        self.assertIn("子代理", said["additionalContext"])

    def test_off(self):
        self.assertEqual(run({"NOTIFY_WHEN_NEEDED": "off"}), (0, ""))

    def test_matcher_covers_compaction(self):
        with open(os.path.join(HOOKS, "hooks.json")) as f:
            matcher = json.load(f)["hooks"]["SessionStart"][0]["matcher"]
        self.assertEqual(set(matcher.split("|")), {"startup", "resume", "clear", "compact"})


if __name__ == "__main__":
    unittest.main()
