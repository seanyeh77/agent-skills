#!/usr/bin/env python3
"""push.sh in a small repository: nothing is published that was not in the list shown before."""
import os, re, shutil, subprocess, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}


class Push(unittest.TestCase):
    def setUp(self):
        self.top = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.top, True)
        os.makedirs(self.top + "/r/scripts")
        shutil.copy(HERE + "/push.sh", self.top + "/r/scripts/push.sh")
        self.checks("exit 0")
        self.sh("git init -q --bare -b main ../up && git init -q -b main && git remote add origin ../up && git add -A"
                " && git commit -qm base && git push -q origin main")
        self.change("old", "a forgotten commit")
        self.change("new", "the release")

    def sh(self, cmd, want=0):
        r = subprocess.run(cmd, shell=True, cwd=self.top + "/r", env=ENV, capture_output=True, text=True)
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

    def test_uncommitted_changes(self):
        self.sh("touch extra")
        self.assertIn("uncommitted", self.sh("scripts/push.sh", 1))


if __name__ == "__main__":
    unittest.main()
