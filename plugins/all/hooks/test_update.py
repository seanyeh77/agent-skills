"""update.py with a repository, a config folder and a claude command of its own. No network."""
import json, os, pathlib, subprocess, sys, tempfile, time, unittest

HOOK = pathlib.Path(__file__).with_name("update.py")
CLAUDE = '''#!%s
import json, os, pathlib, sys, time
conf = pathlib.Path(os.environ["CLAUDE_CONFIG_DIR"])
time.sleep(float(os.environ.get("SLOW", 0)))
with open(conf / "calls", "a") as f: f.write(" ".join(sys.argv[1:]) + "\\n")
with open(conf / "folders", "a") as f: f.write(os.getcwd() + "\\n")
if os.path.exists(conf / "broken") or sys.argv[3] == os.environ.get("BREAK"): sys.exit("it broke")
if sys.argv[2] == "update":
    p = conf / "plugins/installed_plugins.json"; d = json.loads(p.read_text())
    e = d["plugins"][sys.argv[3]][0]; e["version"] = "2"; e["installPath"] = e["installPath"][:-1] + "2"
    p.write_text(json.dumps(d))
''' % sys.executable


class Update(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.d = pathlib.Path(d.name).resolve()
        self.conf, self.repo, self.state = self.d / "100%", self.d / "repo", self.d / "100%/agent-skills-update/shop"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        self.commit()
        self.root = self.conf / "plugins/cache/shop/all/1"
        for v in "12":
            f = self.conf / "plugins/cache/shop/flow" / v / "skills/flow/SKILL.md"
            f.parent.mkdir(parents=True)
            f.write_text(v)
        self.root.mkdir(parents=True)
        self.known()
        entry = lambda n: [{"scope": "user", "version": "1", "installPath": str(self.conf / "plugins/cache/shop" / n / "1")}]
        self.put("plugins/installed_plugins.json", {"plugins": {"all@shop": entry("all"), "flow@shop": entry("flow"), "x@other": entry("x")}})
        (self.d / "bin").mkdir()
        (self.d / "bin/claude").write_text(CLAUDE)
        (self.d / "bin/claude").chmod(0o755)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "DISABLE_", "FORCE_", "AGENT_SKILLS", "GIT_"))}
        self.env |= {"CLAUDE_CONFIG_DIR": str(self.conf), "CLAUDE_PLUGIN_ROOT": str(self.root), "PATH": "%s:%s" % (self.d / "bin", os.environ["PATH"])}

    def git(self, *a):
        subprocess.run(["git", "-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@example.com", *a], check=True, capture_output=True)

    def commit(self):
        self.git("commit", "-q", "--allow-empty", "-m", "x")

    def put(self, name, what):
        (self.conf / name).parent.mkdir(parents=True, exist_ok=True)
        (self.conf / name).write_text(json.dumps(what))

    def known(self, **more):
        self.put("plugins/known_marketplaces.json", {"shop": {"source": {"source": "git", "url": str(self.repo)}, **({"autoUpdate": True} | more)}})

    def hook(self, *args, event="UserPromptSubmit", session="s1", **env):
        r = subprocess.run([sys.executable, "-I", str(HOOK), *args], input=json.dumps({"hook_event_name": event, "session_id": session, "cwd": str(self.d)}),
                           capture_output=True, text=True, env=self.env | env, timeout=30)
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        return json.loads(r.stdout) if r.stdout else None

    def calls(self):
        f = self.conf / "calls"
        return f.read_text().splitlines() if f.exists() else []

    def later(self):
        (self.state / "next").write_text("0")

    def wait(self, true):
        end = time.time() + 20
        while not true():
            self.assertLess(time.time(), end)
            time.sleep(0.02)

    ALL = ["plugin marketplace update shop", "plugin update all@shop --scope user", "plugin update flow@shop --scope user"]

    def test_a_message_updates_in_the_background_and_a_later_one_says_so_once(self):
        self.assertIsNone(self.hook(event="SessionStart"))
        self.assertEqual(self.calls(), [])
        self.assertIsNone(self.hook())
        self.wait(lambda: (self.state / "done").exists())
        self.assertEqual(self.calls(), self.ALL)
        self.assertIsNone(self.hook(event="SessionStart"))   # the same session restarted: the news waits for a message
        said = self.hook()
        self.assertIn("flow 1 → 2", said["systemMessage"])
        self.assertIn(str(self.conf / "plugins/cache/shop/flow/2/skills/flow/SKILL.md"), said["hookSpecificOutput"]["additionalContext"])
        self.assertIsNone(self.hook())
        self.assertIsNone(self.hook(session="new"))

    def test_a_session_in_use_is_not_forgotten(self):
        self.hook()
        f = self.state / "s1.json"
        self.wait(lambda: (self.state / "done").exists())
        self.hook()
        old = time.time() - 40 * 86400
        os.utime(f, (old, old))
        (self.state / "gone.json").write_text("{}")
        os.utime(self.state / "gone.json", (old, old))
        self.hook()
        self.later()
        self.hook("--check")
        self.assertTrue(f.exists())
        self.assertFalse((self.state / "gone.json").exists())

    def test_only_a_new_commit_and_not_before_a_minute(self):
        self.hook("--check")
        self.commit()
        self.hook("--check")
        self.assertEqual(self.calls(), self.ALL)          # within the minute
        self.assertAlmostEqual(float((self.state / "next").read_text()), time.time() + 60, delta=20)
        self.later()
        self.hook("--check")
        self.assertEqual(self.calls(), self.ALL * 2)
        self.later()
        self.hook("--check")
        self.assertEqual(self.calls(), self.ALL * 2)      # nothing new

    def test_a_failure_waits_ten_minutes_and_is_tried_again(self):
        (self.conf / "broken").touch()
        self.hook("--check")
        self.assertFalse((self.state / "done").exists())
        self.assertAlmostEqual(float((self.state / "next").read_text()), time.time() + 600, delta=20)
        (self.conf / "broken").unlink()
        self.later()
        self.hook("--check")
        self.assertEqual(self.calls(), self.ALL[:1] + self.ALL)

    def test_a_second_one_while_the_first_is_at_it(self):
        first = subprocess.Popen([sys.executable, "-I", str(HOOK), "--check"], stdin=subprocess.DEVNULL, env=self.env | {"SLOW": "1"})
        self.wait(lambda: (self.state / "next").exists())
        self.later()                                      # so that only the lock can stop the second
        self.hook("--check")
        self.assertIsNone(first.poll())
        self.assertFalse((self.state / "last-error").exists())
        self.assertEqual(first.wait(30), 0)
        self.assertEqual(self.calls(), self.ALL)

    def test_one_that_cannot_even_start_does_not_stop_the_others(self):
        d = json.loads((self.conf / "plugins/installed_plugins.json").read_text())
        (self.d / "shut").mkdir(mode=0)
        self.addCleanup((self.d / "shut").chmod, 0o700)
        d["plugins"]["all@shop"][0] |= {"scope": "project", "projectPath": str(self.d / "shut")}
        self.put("plugins/installed_plugins.json", d)
        self.hook("--check")
        self.assertEqual(self.calls(), [self.ALL[0], self.ALL[2]])
        self.assertIn("Permission denied", (self.state / "last-error").read_text())
        self.assertFalse((self.state / "done").exists())

    def test_one_that_fails_does_not_stop_the_others(self):
        self.hook("--check", BREAK="all@shop")
        self.assertEqual(self.calls(), self.ALL)
        self.assertFalse((self.state / "done").exists())
        self.assertRegex((self.state / "last-error").read_text(), "all: it broke")
        self.later()
        self.hook("--check")
        self.assertTrue((self.state / "done").exists())
        self.assertFalse((self.state / "last-error").exists())

    def test_one_that_the_marketplace_no_longer_has(self):
        self.put("market/.claude-plugin/marketplace.json", {"plugins": [{"name": "flow"}]})
        self.known(installLocation=str(self.conf / "market"))
        self.hook("--check", BREAK="all@shop")
        self.assertEqual(self.calls(), [self.ALL[0], self.ALL[2]])
        self.assertTrue((self.state / "done").exists())

    def test_a_clock_set_back(self):
        self.state.mkdir(parents=True)
        (self.state / "next").write_text(str(time.time() + 86400))
        self.hook("--check")
        self.assertEqual(self.calls(), self.ALL)

    def test_git_asks_nothing(self):
        git = self.d / "bin/git"
        git.write_text('#!/bin/sh\nenv > "$CLAUDE_CONFIG_DIR/git-env"\nexit 1\n')
        git.chmod(0o755)
        self.hook("--check")
        env = (self.conf / "git-env").read_text().splitlines()
        for line in ("GIT_TERMINAL_PROMPT=0", "GIT_ASKPASS=", "SSH_ASKPASS_REQUIRE=never", "GCM_INTERACTIVE=never"):
            self.assertIn(line, env)

    def test_silent_where_it_is_not_wanted(self):
        self.hook("--check", AGENT_SKILLS_UPDATE="off")
        for off in ("DISABLE_UPDATES", "DISABLE_AUTOUPDATER", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"):
            self.hook("--check", **{off: "1"})
        self.hook("--check", DISABLE_AUTOUPDATER="1", FORCE_AUTOUPDATE_PLUGINS="0")
        self.hook("--check", CLAUDE_PLUGIN_ROOT=str(self.d / "clone/plugins/all"))
        self.known(autoUpdate=False)
        self.hook("--check")
        self.known()
        self.put("settings.json", {"extraKnownMarketplaces": {"shop": {"autoUpdate": False}}})   # the settings win
        self.hook("--check")
        self.assertEqual(self.calls(), [])
        self.assertFalse(self.state.exists())
        self.known(autoUpdate=None)
        self.put("settings.json", {"extraKnownMarketplaces": {"shop": {"autoUpdate": True}}})
        self.hook("--check", DISABLE_AUTOUPDATER="1", FORCE_AUTOUPDATE_PLUGINS="1")
        self.assertEqual(self.calls(), self.ALL)

    def project(self, path):
        p = self.conf / "plugins/installed_plugins.json"
        d = json.loads(p.read_text())
        d["plugins"]["flow@shop"][0] |= {"scope": "project", "projectPath": str(path)}
        p.write_text(json.dumps(d))

    def test_a_project_install_is_updated_in_its_folder(self):
        (self.d / "app").mkdir()
        self.project(self.d / "app")
        self.hook("--check")
        self.assertEqual(self.calls(), self.ALL[:2] + ["plugin update flow@shop --scope project"])
        self.assertEqual((self.conf / "folders").read_text().splitlines()[2], str(self.d / "app"))

    def test_a_project_install_is_named_only_there(self):
        for project, named in ((self.d, True), (self.d.parent, True), (str(self.d)[:-1], False), (self.d / "gone", False)):
            self.project(project)
            self.hook(event="SessionStart", session="s-%s" % len(str(project)))
            self.assertEqual("flow" in json.loads((self.state / ("s-%s.json" % len(str(project)))).read_text()), named, project)

    def test_a_project_folder_that_is_gone(self):
        self.project(self.d / "gone")
        self.hook("--check")
        self.assertEqual(self.calls(), self.ALL[:2])      # its folder is gone
        self.assertTrue((self.state / "done").exists())

    def test_input_that_is_not_what_it_expects(self):
        self.put("plugins/installed_plugins.json", [])
        self.assertIsNone(self.hook())
        self.put("plugins/known_marketplaces.json", {"shop": 3})
        self.assertIsNone(self.hook())


if __name__ == "__main__":
    unittest.main()
