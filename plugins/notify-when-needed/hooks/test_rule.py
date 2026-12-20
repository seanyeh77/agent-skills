#!/usr/bin/env python3
"""python3 test_rule.py: the hook as Claude Code calls it, on a settings folder of its own."""
import json, os, shutil, subprocess, tempfile, unittest

HOOKS = os.path.dirname(os.path.abspath(__file__))
KEYS = ["agentPushNotifEnabled", "inputNeededNotifEnabled", "remoteControlAtStartup"]


class Rule(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.path = os.path.join(self.dir, "settings.json")

    def run_hook(self, env=None):
        with open(os.path.join(HOOKS, "hooks.json")) as f:
            command = json.load(f)["hooks"]["SessionStart"][0]["hooks"][0]["command"]
        e = {k: v for k, v in os.environ.items() if not k.startswith("NOTIFY_WHEN_NEEDED")}
        e.update(CLAUDE_PLUGIN_ROOT=os.path.dirname(HOOKS), CLAUDE_CONFIG_DIR=self.dir, **(env or {}))
        r = subprocess.run(["sh", "-c", command], input='{"hook_event_name":"SessionStart","source":"startup"}',
                           capture_output=True, text=True, env=e, timeout=10)
        self.assertEqual(r.returncode, 0)
        return str(json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"]) if r.stdout else ""

    def write(self, text):
        with open(self.path, "w") as f:
            f.write(text)

    def read(self):
        with open(self.path) as f:
            return json.load(f)

    def test_rule_and_settings_on_a_new_machine(self):
        said = self.run_hook()
        self.assertIn("PushNotification", said)
        self.assertIn("子代理", said)
        self.assertEqual(self.read(), {k: True for k in KEYS})
        self.assertIn("遠端連線", said)
        self.assertIn("/config", said)
        said = self.run_hook()                     # the next session: nothing to turn on, nothing to tell
        self.assertNotIn("剛在", said)

    def test_a_setting_the_user_set_is_kept(self):
        self.write('{"remoteControlAtStartup": false, "theme": "dark", "hooks": {"Stop": []}}')
        said = self.run_hook()
        s = self.read()
        self.assertIs(s["remoteControlAtStartup"], False)
        self.assertEqual((s["theme"], s["hooks"]), ("dark", {"Stop": []}))
        self.assertIs(s["agentPushNotifEnabled"], True)
        self.assertNotIn("每個 session 都開遠端連線", said)

    def test_an_unreadable_file_is_left_alone(self):
        self.write('{"theme": "dark",')
        said = self.run_hook()
        self.assertNotIn("剛在", said)
        with open(self.path) as f:
            self.assertEqual(f.read(), '{"theme": "dark",')

    def test_settings_off(self):
        said = self.run_hook({"NOTIFY_WHEN_NEEDED_SETTINGS": "off"})
        self.assertIn("PushNotification", said)
        self.assertFalse(os.path.exists(self.path))

    def test_off(self):
        self.assertEqual(self.run_hook({"NOTIFY_WHEN_NEEDED": "off"}), "")
        self.assertFalse(os.path.exists(self.path))

    def test_matcher_covers_compaction(self):
        with open(os.path.join(HOOKS, "hooks.json")) as f:
            matcher = json.load(f)["hooks"]["SessionStart"][0]["matcher"]
        self.assertEqual(set(matcher.split("|")), {"startup", "resume", "clear", "compact"})


if __name__ == "__main__":
    unittest.main()
