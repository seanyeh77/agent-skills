#!/usr/bin/env python3
"""python3 test_stale_skill.py: the hook as Claude Code calls it, on made-up plugin folders."""
import json, os, shutil, subprocess, sys, tempfile, time, unittest
os.environ["LEAN_DEV_FLOW_LOG"] = "off"   # the hooks run by these tests do not count as real use

HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "stale_skill.py")
ME = {"name": "me"}


class Stale(unittest.TestCase):
    def setUp(self):
        self.top = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.top, True)
        self.own = self.plugin("cache/shop/flow/1.0.0", "flow", "1.0.0")
        self.clock = time.time() - 1000

    def plugin(self, path, name, version=None, author=ME, skill=True):
        d = os.path.join(self.top, "plugins", path)
        os.makedirs(d + "/.claude-plugin")
        if skill:
            os.makedirs(d + "/skills/" + name)
        info = {"name": name}
        if version:
            info.update(version=version, author=author)
        with open(d + "/.claude-plugin/plugin.json", "w") as f:
            json.dump(info, f)
        return d

    def loaded(self, d, pid=None, start=None):
        """The mark that Claude Code leaves in a copy that a running process has loaded."""
        pid = pid or os.getpid()
        if start is None and os.path.exists("/proc/self/stat"):
            with open("/proc/%d/stat" % os.getpid()) as f:
                start = f.read().rsplit(")", 1)[1].split()[19]
        os.makedirs(d + "/.in_use", exist_ok=True)
        with open(d + "/.in_use/%d" % pid, "w") as f:
            json.dump({"pid": pid, "procStart": start}, f)
        self.clock += 10
        os.utime(f.name, (self.clock, self.clock))

    def call(self, source="", raw=None, project=""):
        t = time.time()
        r = subprocess.run([sys.executable, HOOK], input='{"source":"clear"}' if raw is None else raw, capture_output=True, text=True,
                           env={**os.environ, "CLAUDE_CONFIG_DIR": self.top, "CLAUDE_PLUGIN_ROOT": self.own,
                                "CLAUDE_PID": str(os.getpid()), "LEAN_DEV_FLOW_SOURCE": source, "DISABLE_AUTOUPDATER": "",
                                "XDG_CONFIG_HOME": self.top, "CLAUDE_PROJECT_DIR": project})
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        self.assertLess(time.time() - t, 2)
        if not r.stdout:
            return ""
        out = json.loads(r.stdout)
        self.assertEqual(out["systemMessage"], out["hookSpecificOutput"]["additionalContext"])
        self.assertNotIn("\n", out["systemMessage"])
        return out["systemMessage"]

    def test_quiet_when_all_is_well(self):
        self.assertEqual(self.call(), "")
        self.plugin("synced/b/deck", "deck", "1.0.0")
        self.loaded(self.plugin("synced/b/deck~g2", "deck", "1.1.0"))
        self.plugin("marketplaces/shop/plugins/deck", "deck", "1.0.9")
        self.assertEqual(self.call(), "")

    def test_newer_synced_copy_on_disk(self):
        self.loaded(self.plugin("synced/b/deck~g2", "deck"))
        self.plugin("synced/b/deck~g10", "deck", "1.2.0")
        out = self.call()
        self.assertIn("deck", out)
        self.assertIn("1.2.0", out)
        self.assertIn("/clear", out)
        self.assertNotIn("Check for updates", out)     # it is here already

    def test_a_plugin_that_is_turned_off_is_not_loaded(self):
        self.loaded(self.plugin("synced/b/deck", "deck"))
        self.plugin("synced/b/deck~g2", "deck")
        self.loaded(self.plugin("cache/shop/pad/1.0.0", "pad", "1.0.0"))
        open(self.top + "/plugins/cache/shop/pad/1.0.0/.orphaned_at", "w").close()
        self.plugin("cache/shop/pad/1.1.0", "pad", "1.1.0")
        project = self.top + "/project"
        os.makedirs(project + "/.claude")

        def off(path, **plugins):
            with open(path, "w") as f:
                json.dump({"enabledPlugins": {k.replace("_at_", "@"): v for k, v in plugins.items()}}, f)
        user, shared, local = self.top + "/settings.json", project + "/.claude/settings.json", project + "/.claude/settings.local.json"
        out = self.call(project=project)
        self.assertIn("deck", out)
        self.assertIn("pad", out)
        off(local, deck_at_synced=False)
        out = self.call(project=project)
        self.assertNotIn("deck", out)
        self.assertIn("pad", out)
        off(user, pad_at_shop=False)
        self.assertEqual(self.call(project=project), "")
        off(shared, pad_at_shop=True)            # the project wins over the user, the local file over both
        self.assertIn("pad", self.call(project=project))
        off(local, deck_at_synced=False, pad_at_shop=False)
        self.assertEqual(self.call(project=project), "")

    def test_the_last_mark_counts(self):
        # After /reload-plugins a process has marks in the old copy and in the new one.
        old, new = self.plugin("cache/shop/deck/1.9.0", "deck", "1.9.0"), self.plugin("cache/shop/deck/1.10.0", "deck", "1.10.0")
        open(old + "/.orphaned_at", "w").close()
        self.loaded(old)
        self.assertIn("1.9.0", self.call())
        self.loaded(new)
        self.assertEqual(self.call(), "")

    def test_marks_of_another_process(self):
        old = self.plugin("synced/b/deck", "deck", "1.0.0")
        self.plugin("synced/b/deck~g2", "deck", "1.1.0")
        self.loaded(old, pid=1)
        self.assertEqual(self.call(), "")
        if os.path.exists("/proc/self/stat"):
            self.loaded(old, start="1")                  # the same number, an earlier process
            self.assertEqual(self.call(), "")

    def test_newer_source(self):
        self.loaded(self.plugin("synced/b/deck", "deck", "1.9.0"))
        self.plugin("marketplaces/shop/plugins/deck", "deck", "1.10.0")
        out = self.call()
        self.assertRegex(out, "1.9.0.*1.10.0.*Check for updates.*重開")
        self.assertNotIn("/reload-plugins", out)     # a synced copy is refreshed only by a restart

    def test_source_at_the_start_without_marks(self):
        self.plugin("synced/b/deck", "deck", "1.9.0")
        self.plugin("marketplaces/shop/plugins/deck", "deck", "1.10.0")
        self.assertIn("1.10.0", self.call())

    def test_source_repository_counts_what_is_published(self):
        repo = self.top + "/src"
        env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull}
        sh = lambda c: subprocess.run(c, shell=True, check=True, cwd=repo, env=env)
        shutil.copytree(self.plugin("x", "deck", "2.0.0"), repo + "/plugins/deck")
        sh("git init -q && git add -A && git -c user.name=t -c user.email=t@example.com commit -qm x && git update-ref refs/remotes/origin/main HEAD")
        self.loaded(self.plugin("synced/b/deck", "deck", "1.9.0"))
        sh("sed -i.bak s/2.0.0/3.0.0/ plugins/deck/.claude-plugin/plugin.json")
        self.assertIn("2.0.0", self.call(repo))
        self.assertEqual(self.call("off"), "")
        self.assertEqual(self.call(self.top + "/nosuch"), "")

    def test_installed_from_a_marketplace(self):
        self.plugin("synced/b/flow", "flow", "1.1.0")
        out = self.call()
        self.assertRegex(out, "flow 1.0.0.*1.1.0.*claude plugin update flow@shop.*重開 Claude Code（.*/reload-plugins，遠端連線不能用")
        units = self.top + "/systemd/user"
        os.makedirs(units)
        with open(units + "/other.path", "w") as f:
            f.write("[Path]\n")
        self.assertIn("重開 Claude Code", self.call())
        with open(units + "/cck-restart.path", "w") as f:
            f.write("# Written by cck trigger install; cck trigger remove deletes it.\n")
        out = self.call()
        self.assertIn("再等 cck 在這段對話閒置 10 分鐘後自動重開", out)
        self.assertNotIn("打 /reload-plugins，", out)

    def shop(self, settings=None, **entry):
        for name, d in (("plugins/known_marketplaces", {"shop": {"source": {"source": "github", "repo": "a/b"}, **entry}}),
                        ("settings", {"extraKnownMarketplaces": {"shop": settings or {}}})):
            with open("%s/%s.json" % (self.top, name), "w") as f:
                json.dump(d, f)

    def test_auto_update_not_turned_on_is_said_once(self):
        self.shop()
        self.assertEqual(self.call("off"), "")
        self.assertRegex(self.call(), "shop 沒有打開自動更新.*/plugin.*autoUpdate")
        self.assertEqual(self.call(), "")

    def test_auto_update_on_or_refused_or_not_possible(self):
        for settings, entry in ((None, {"autoUpdate": True}), (None, {"autoUpdate": False}), ({"autoUpdate": True}, {}),
                                (None, {"source": {"source": "directory", "path": "/x"}})):
            self.shop(settings, **entry)
            self.assertEqual(self.call(), "", (settings, entry))
        self.shop()
        self.own = self.plugin("synced/b/flow", "flow", "1.0.0")       # claude.ai, not a marketplace of this machine
        self.assertEqual(self.call(), "")

    def test_auto_update_together_with_an_old_copy(self):
        self.shop()
        self.plugin("synced/b/flow", "flow", "1.1.0")
        self.assertRegex(self.call(), "flow 1.0.0.*1.1.0.*shop 沒有打開自動更新")
        self.assertNotIn("自動更新", self.call())

    def test_plugins_of_others(self):
        self.loaded(self.plugin("cache/shop/theirs/1.0.0", "theirs", "1.0.0", {"name": "other"}))
        self.plugin("marketplaces/shop/plugins/theirs", "theirs", "2.0.0", {"name": "other"})
        self.loaded(self.plugin("synced/b/deck", "deck", "1.0.0"))
        self.plugin("marketplaces/shop/plugins/deck", "deck", "2.0.0", {"name": "other"})     # only the name is the same
        self.assertEqual(self.call(), "")

    def test_many(self):
        for i in range(6):
            self.loaded(self.plugin("synced/b/p%d" % i, "p%d" % i, "1.0.0"))
            self.plugin("synced/b/p%d~g2" % i, "p%d" % i, "1.1.0")
        self.assertIn("等 6 個", self.call())

    def test_quiet_on_anything_unexpected(self):
        self.loaded(self.plugin("synced/b/deck", "deck", "1.0.0"))
        d = self.plugin("synced/b/deck~g2", "deck", "1.1.0")
        for text in ("", "[]", '{"name":3,"version":[],"author":"x"}', "\xff"):
            with open(d + "/.claude-plugin/plugin.json", "w", encoding="latin1") as f:
                f.write(text)
            self.call()
        with open(self.top + "/plugins/synced/b/deck/.in_use/%d" % os.getpid(), "w") as f:
            f.write("[")
        self.call()
        shutil.rmtree(self.top + "/plugins")
        self.assertEqual(self.call(), "")


if __name__ == "__main__":
    unittest.main()
