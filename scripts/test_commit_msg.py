#!/usr/bin/env python3
# reads: .githooks/commit-msg plugins/lean-dev-flow/skills/lean-dev-flow/references/commits.md
"""python3 test_commit_msg.py: .githooks/commit-msg, by itself and in a real repository."""
import os, shutil, subprocess, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
HOOK = os.path.join(HERE, "..", ".githooks", "commit-msg")
GUIDE = os.path.join(HERE, "..", "plugins", "lean-dev-flow", "skills", "lean-dev-flow", "references", "commits.md")


class CommitMsg(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)

    def say(self, text):
        with open(self.dir + "/m", "w", encoding="utf-8") as f:
            f.write(text)
        r = subprocess.run([HOOK, self.dir + "/m"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 1 if r.stderr else 0, r.stderr)
        return r.stderr

    def test_good_ones_pass(self):
        with open(GUIDE, encoding="utf-8") as f:
            example = f.read().split("```\n")[3]
        self.assertTrue(example.startswith("fix(upload): "), example)
        for text in (example, "feat: add x", "feat(api)!: drop v1\n\nBREAKING CHANGE: use v2", "docs: README names the hook", "fix: API answers twice",
                     "fix: " + "x" * 67, "Merge lane-任務", 'Revert "寫註解的規則"', "fixup! 舊的", 'Reapply "寫註解的規則"', "revert: drop x\n\nRefs: 1234567", "fix: a\n\nb\n\nSigned-off-by: 王小明 <" + "x" * 70 + "@example.com>\nCo-authored-by: A <a@b.c>", "fix: a\n\nCc: 王小明 <a@b.c>\nThanks-to: 王小明\nLink: https://example.com/日本語", "fix: a\n\n(cherry picked from commit " + "a" * 60 + ")", "fix(web): keep `說明.md` and \"儲存\"",
                     "fix: a\n\nhttps://example.com/" + "x" * 80, "fix: a\n# 請輸入提交訊息\n", "fix: a\n\nb\n# ------------------------ >8 ------------------------\n+中文 " + "x" * 90, "",
                     "fix: café — naïve"):
            self.assertEqual(self.say(text), "", text)

    def test_bad_ones_are_refused_and_say_why(self):
        for text, why in (("add x", "<type>(<scope>)"), ("feature: x", "<type>(<scope>)"), ("feat:x", "<type>(<scope>)"), ("feat(): x", "<type>(<scope>)"),
                          ("lean-dev-flow 1.35.0：寫註解的規則", "<type>(<scope>)"), ("fix: Add x", "small letter"), ("fix: A new x", "small letter"), ("fix: x.", "full stop"),
                          ("fix: " + "x" * 68, "73 characters"), ("fix: a\nb", "empty line"), ("fix: a\n\n" + "x " * 40, "line 3 has 79"),
                          ("feat!: x", "BREAKING CHANGE"), ("feat: x\n\nBREAKING CHANGE: use v2", "! after the type"), ("revert: x", "Refs"), ("fix: a\n\nNote: " + "x " * 40 + "\n\nend", "line 3 has"), ("fix: 修正 x", "in English"), ("fix: a\n\n因為壞了", "in English"), ("fix: a\n\nWhy: 因為壞了", "in English")):
            self.assertIn(why, self.say(text), text)

    def test_in_a_repository(self):
        def git(*a):
            return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.hooksPath=.git/hooks", *a], cwd=self.dir, capture_output=True, text=True)
        git("init", "-q", "-b", "main")
        os.makedirs(self.dir + "/.githooks")
        shutil.copy(HOOK, self.dir + "/.githooks")
        os.makedirs(self.dir + "/.git/hooks", exist_ok=True)
        os.symlink("../../.githooks/commit-msg", self.dir + "/.git/hooks/commit-msg")       # as CLAUDE.md says
        r = git("commit", "-q", "--allow-empty", "-m", "Add x")
        self.assertEqual((r.returncode, "not committed" in r.stderr), (1, True), r.stderr)
        self.assertEqual(git("commit", "-q", "--allow-empty", "-m", "feat: add x").returncode, 0)
        git("checkout", "-q", "-b", "lane-a"); git("commit", "-q", "--allow-empty", "-m", "fix: y"); git("checkout", "-q", "main")
        self.assertEqual(git("merge", "-q", "--no-ff", "-m", "Merge lane-a", "lane-a").returncode, 0)
        self.assertEqual(git("log", "--format=%s", "-1").stdout, "Merge lane-a\n")


if __name__ == "__main__":
    unittest.main()
