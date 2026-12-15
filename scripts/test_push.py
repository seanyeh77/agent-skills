#!/usr/bin/env python3
"""push.sh in a small repository: nothing is published that was not in the list shown before."""
import json, os, re, shutil, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
# Stands in for the claude command, so that a test never touches the real installed plugins. installed.json holds
# what is installed; "plugin update" copies the version from served.json (what the marketplace serves after its update).
FAKE = """#!%s
import json, os, sys
d = os.path.dirname(os.path.abspath(__file__))
args = sys.argv[1:]
open(d + "/calls", "a").write(" ".join(args) + "\\n")
have = json.load(open(d + "/installed.json"))
if args[:2] == ["plugin", "list"]:
    print(json.dumps([{"id": k, "version": v} for k, v in have.items()]))
elif args[:2] == ["plugin", "update"]:
    have[args[2]] = json.load(open(d + "/served.json")).get(args[2], have[args[2]])
    json.dump(have, open(d + "/installed.json", "w"))
""" % sys.executable


class Push(unittest.TestCase):
    def setUp(self):
        self.top = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.top, True)
        os.makedirs(self.top + "/bin")
        with open(self.top + "/bin/claude", "w") as f:
            f.write(FAKE)
        os.chmod(self.top + "/bin/claude", 0o755)
        self.installed({}, {})
        self.env = {**ENV, "PATH": self.top + "/bin:" + os.environ["PATH"]}
        os.makedirs(self.top + "/r/scripts")
        shutil.copy(HERE + "/push.sh", self.top + "/r/scripts/push.sh")
        self.checks("exit 0")
        self.sh("git init -q --bare -b main ../up && git init -q -b main && git remote add origin ../up && git add -A"
                " && git commit -qm base && git push -q origin main")
        self.change("old", "a forgotten commit")
        self.change("new", "the release")

    def sh(self, cmd, want=0):
        r = subprocess.run(cmd, shell=True, cwd=self.top + "/r", env=self.env, capture_output=True, text=True)
        self.assertEqual(r.returncode, want, cmd + "\n" + r.stdout + r.stderr)
        return r.stdout + r.stderr

    def checks(self, body):
        with open(self.top + "/r/scripts/check.sh", "w") as f:
            f.write("#!/bin/sh\n%s\n" % body)
        os.chmod(self.top + "/r/scripts/check.sh", 0o755)

    def change(self, plugin, message):
        self.sh("mkdir -p plugins/%s && echo x >> plugins/%s/f && git add -A && git commit -qm '%s'" % (plugin, plugin, message))

    def code(self):
        return re.search(r"scripts/push\.sh ([0-9a-f]{8})$", self.sh("scripts/push.sh", 3), re.M)[1]

    def published(self, branch="main"):
        return self.sh("git -C ../up log --format=%%s %s" % branch).splitlines()

    def test_lists_everything_and_stops(self):
        out = self.sh("scripts/push.sh", 3)
        self.assertRegex(out, r"a forgotten commit +\[old\]")
        self.assertRegex(out, r"the release +\[new\]")
        self.assertEqual(self.published(), ["base"])

    def test_the_code_pushes(self):
        self.sh("scripts/push.sh " + self.code())
        self.assertEqual(self.published(), ["the release", "a forgotten commit", "base"])
        self.assertIn("nothing to push", self.sh("scripts/push.sh"))

    def test_a_changed_list_needs_a_new_code(self):
        code = self.code()
        self.change("late", "came later")
        self.assertIn("show", self.sh("scripts/push.sh " + code, 1))
        self.sh("git reset -q --hard HEAD~1 && git switch -qc other")      # the same commits to another branch
        self.sh("scripts/push.sh " + code, 1)
        self.assertEqual(self.published(), ["base"])

    def test_checks_still_decide(self):
        self.checks("exit 1")
        self.sh("git commit -qam 'broken'")
        self.sh("scripts/push.sh " + self.code(), 1)
        self.assertEqual(self.published(), ["base"])

    def test_a_commit_made_during_the_checks_stays_here(self):
        self.checks("git commit -q --allow-empty -m 'during the checks'")
        self.sh("git commit -qam 'slow checks'")
        self.sh("scripts/push.sh " + self.code())
        self.assertEqual(self.published()[0], "slow checks")

    def installed(self, now, served):
        for name, d in (("installed", now), ("served", served)):
            with open("%s/bin/%s.json" % (self.top, name), "w") as f:
                json.dump(d, f)

    def calls(self):
        with open(self.top + "/bin/calls") as f:
            return f.read()

    def released(self, version):
        """This repository becomes a marketplace whose plugin "new" is at version."""
        os.makedirs(self.top + "/r/.claude-plugin", exist_ok=True)
        os.makedirs(self.top + "/r/plugins/new/.claude-plugin", exist_ok=True)
        with open(self.top + "/r/.claude-plugin/marketplace.json", "w") as f:
            json.dump({"name": "m"}, f)
        with open(self.top + "/r/plugins/new/.claude-plugin/plugin.json", "w") as f:
            json.dump({"name": "new", "version": version}, f)
        self.sh("git add -A && git commit -qm 'release %s'" % version)

    def test_after_a_push_the_installed_copy_is_updated(self):
        self.released("1.1.0")
        self.installed({"new@m": "1.0.0", "other@elsewhere": "9"}, {"new@m": "1.1.0"})
        self.assertIn("/reload-plugins", self.sh("scripts/push.sh " + self.code()))
        calls = self.calls()
        self.assertIn("plugin marketplace update m", calls)
        self.assertIn("plugin update new@m", calls)
        self.assertNotIn("other", calls)

    def test_an_installed_copy_that_stays_old_is_reported(self):
        self.released("1.1.0")
        self.installed({"new@m": "1.0.0"}, {})
        out = self.sh("scripts/push.sh " + self.code(), 4)
        self.assertIn("installed new is 1.0.0, the repository has 1.1.0", out)
        self.assertIn("claude plugin update <plugin>@m", out)
        self.assertEqual(self.published()[0], "release 1.1.0")

    def test_nothing_installed_or_another_branch_changes_nothing(self):
        self.released("1.1.0")
        self.sh("scripts/push.sh " + self.code())
        self.assertNotIn("plugin update", self.calls())
        os.remove(self.top + "/bin/calls")
        self.installed({"new@m": "1.0.0"}, {})
        self.sh("git switch -qc side && git commit -q --allow-empty -m side")
        self.sh("scripts/push.sh " + self.code())
        self.assertFalse(os.path.exists(self.top + "/bin/calls"))

    def test_uncommitted_changes(self):
        self.sh("touch extra")
        self.assertIn("uncommitted", self.sh("scripts/push.sh", 1))


if __name__ == "__main__":
    unittest.main()
