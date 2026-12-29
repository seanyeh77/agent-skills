#!/usr/bin/env python3
"""python3 test_rule.py: the hook as Claude Code calls it, on a settings folder of its own."""
import importlib.util, json, os, shutil, subprocess, tempfile, tomllib, unittest, unittest.mock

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
        self.assertNotIn("settings.json", said)    # not announced: every new container is a first time
        self.assertEqual(self.run_hook(), said)

    def test_a_setting_the_user_set_is_kept(self):
        self.write('{"remoteControlAtStartup": false, "theme": "dark", "hooks": {"Stop": []}}')
        self.run_hook()
        s = self.read()
        self.assertIs(s["remoteControlAtStartup"], False)
        self.assertEqual((s["theme"], s["hooks"]), ("dark", {"Stop": []}))
        self.assertIs(s["agentPushNotifEnabled"], True)

    def test_an_unreadable_file_is_left_alone(self):
        self.write('{"theme": "dark",')
        self.assertIn("PushNotification", self.run_hook())
        with open(self.path) as f:
            self.assertEqual(f.read(), '{"theme": "dark",')

    def test_settings_off(self):
        said = self.run_hook({"NOTIFY_WHEN_NEEDED_SETTINGS": "off"})
        self.assertIn("PushNotification", said)
        self.assertFalse(os.path.exists(self.path))

    def test_off(self):
        self.assertEqual(self.run_hook({"NOTIFY_WHEN_NEEDED": "off"}), "")
        self.assertFalse(os.path.exists(self.path))

    def test_keep_going_has_its_own_switch(self):
        said = self.run_hook()
        self.assertIn("固定授權", said)
        self.assertIn("commit、合併和推送的固定授權", said)
        self.assertIn("仍然要他同意：強制推送", said)
        self.assertIn("先查這個 session 做不做得到", said)
        self.assertIn("動手前一次問完，不留到最後", said)
        ask, free = said.split("- 仍然要他同意")[1].split("- 不用再問")
        for text in ("第一次部署到一個環境", "刪除或改名資料庫欄位", "改主機設定", "花錢"):
            self.assertIn(text, ask)
        for text in ("只新增的資料庫修改", "有自動備份", "確認沒有人在用", "能換回舊版"):
            self.assertIn(text, free)
        self.assertIn("外觀、配色、命名、預設值也一樣，照建議做", said)
        self.assertIn("推送自己一個指令", said)
        self.assertIn("不拆開、不換方法重試同一個動作", said)
        said = self.run_hook({"NOTIFY_WHEN_NEEDED_KEEP_GOING": "off"})
        self.assertNotIn("固定授權", said)
        self.assertIn("PushNotification", said)

    def test_matcher_covers_compaction(self):
        with open(os.path.join(HOOKS, "hooks.json")) as f:
            matcher = json.load(f)["hooks"]["SessionStart"][0]["matcher"]
        self.assertEqual(set(matcher.split("|")), {"startup", "resume", "clear", "compact"})


class Codex(unittest.TestCase):
    LINE = 'notification_method = "osc9"'

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.path = self.dir + "/config.toml"

    def fake_tmux(self, says="ghostty 1.4.0 1 on"):
        """a PATH with a tmux that answers this"""
        with open(self.dir + "/tmux", "w") as f:
            f.write("#!/bin/sh\necho '%s'\n" % says)
        os.chmod(self.dir + "/tmux", 0o755)
        return self.dir + ":" + os.environ["PATH"]

    def config(self, text, tmux="ghostty 1.4.0 1 on", **env):
        """what is in config.toml after the hook ran on text (None: no file), and what the hook said"""
        if text is not None:
            with open(self.path, "w") as f:
                f.write(text)
        path = self.fake_tmux(tmux)
        with open(os.path.join(HOOKS, "hooks.json")) as f:
            command = json.load(f)["hooks"]["SessionStart"][0]["hooks"][0]["command"]
        root, e = os.path.dirname(HOOKS), {k: v for k, v in os.environ.items() if not k.startswith("NOTIFY_WHEN_NEEDED")}
        e.update(PLUGIN_ROOT=root, CLAUDE_PLUGIN_ROOT=root, CODEX_HOME=self.dir, CLAUDE_CONFIG_DIR=self.dir + "/claude", TMUX="x",
                 PATH=path)
        r = subprocess.run(["sh", "-c", command], input="{}", capture_output=True, text=True, env={**e, **env}, timeout=10)
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        self.assertFalse(os.path.exists(self.dir + "/claude"))                  # the settings of Claude Code are not touched
        self.assertNotIn("PushNotification", r.stdout)
        if not os.path.exists(self.path):
            return None, r.stdout
        with open(self.path) as f:
            return f.read(), r.stdout

    def test_sets_it_once_and_changes_nothing_else(self):
        for text in (None, "", 'model = "x"', 'model = "x"\n\n[tui]\ntheme = "a" # [tui]\n\n[projects."/a"]\ntrust_level = "trusted"\n',
                     '[tui.keymap]\na = "b"\n', "[tui]  # mine\n", "[tui]"):
            if os.path.exists(self.path):
                os.remove(self.path)
            got, said = self.config(text)
            old, new = tomllib.loads(text or ""), tomllib.loads(got)
            self.assertEqual(new["tui"].pop("notification_method"), "osc9", text)
            self.assertEqual({k: v for k, v in new.items() if v}, {k: v for k, v in old.items() if v}, text)
            for line in (text or "").splitlines():
                self.assertIn(line, got.splitlines())
            self.assertIn("osc9", said)
            self.assertEqual(self.config(got), (got, ""))                       # the next time: nothing to do, nothing to tell

    def test_leaves_alone_what_the_user_set_or_it_does_not_know(self):
        for text in ('[tui]\nnotification_method = "bel"\n', "[tui]\nnotifications = false\n", '[tui]\nnotification_condition = "always"\n',
                     'notify = ["x"]\n', 'x = """\n[tui]\n"""\n', 'tui = { theme = "a" }\n', 'tui.theme = "a"\n', "[tui\n"):
            self.assertEqual(self.config(text), (text, ""), text)

    def test_only_where_the_text_arrives(self):
        for tmux in ("ghostty 1.4.0 1 off", "ghostty 1.4.0 0 on", "xterm 390 1 on", " 1 on", ""):
            self.assertEqual(self.config("", tmux), ("", ""), tmux)
        self.assertEqual(self.config("", TMUX=""), ("", ""))
        for off in ("NOTIFY_WHEN_NEEDED", "NOTIFY_WHEN_NEEDED_SETTINGS"):
            self.assertEqual(self.config("", **{off: "off"}), ("", ""))

    def test_windows_line_ends_stay(self):
        for text in (b'model = "x"\r\n', b'[tui]\r\ntheme = "a"\r\n'):
            with open(self.path, "wb") as f:
                f.write(text)
            self.config(None)
            with open(self.path, "rb") as f:
                got = f.read()
            self.assertIn(self.LINE.encode(), got)
            self.assertEqual(got.count(b"\n"), got.count(b"\r\n"))
            self.assertEqual([x for x in text.splitlines() if x not in got.splitlines()], [])

    def test_nobody_else_reads_a_new_file_or_the_one_being_written(self):
        self.config(None)
        self.assertEqual(os.stat(self.path).st_mode & 0o7777, 0o600)
        spec = importlib.util.spec_from_file_location("rule", HOOKS + "/rule.py")
        rule = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(rule)
        seen = []
        with unittest.mock.patch.object(rule.os, "chmod", lambda p, mode: seen.append(os.stat(p).st_mode & 0o7777)):
            self.assertTrue(rule.write(self.path, "x"))
        self.assertEqual(seen, [0o600])

    def test_the_mode_stays(self):
        for text in ("", 'model = "x"\n'):
            for mode in (0o600, 0o640):
                with open(self.path, "w") as f:
                    f.write(text)
                os.chmod(self.path, mode)
                self.assertIn(self.LINE, self.config(None)[0])
                self.assertEqual(os.stat(self.path).st_mode & 0o7777, mode)

    @unittest.skipIf(os.geteuid() == 0, "root reads everything")
    def test_a_file_it_cannot_read_is_not_replaced(self):
        with open(self.path, "w") as f:
            f.write('model = "x"\n')
        os.chmod(self.path, 0)
        self.addCleanup(os.chmod, self.dir, 0o700)
        root = os.path.dirname(HOOKS)
        r = subprocess.run(["python3", "-I", HOOKS + "/rule.py"], input="{}", capture_output=True, text=True, timeout=10,
                           env={"PATH": self.fake_tmux(), "TMUX": "x", "PLUGIN_ROOT": root, "CLAUDE_PLUGIN_ROOT": root, "CODEX_HOME": self.dir})
        os.chmod(self.path, 0o600)
        with open(self.path) as f:
            self.assertEqual((f.read(), r.stdout), ('model = "x"\n', ""))

    def test_a_link_stays_a_link(self):
        os.symlink("real.toml", self.path)
        self.assertIn(self.LINE, self.config("")[0])
        self.assertTrue(os.path.islink(self.path))


if __name__ == "__main__":
    unittest.main()
