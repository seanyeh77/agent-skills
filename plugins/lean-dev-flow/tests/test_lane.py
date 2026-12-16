#!/usr/bin/env python3
"""python3 test_lane.py: lane.sh in a small repository; what must never happen is that work is deleted."""
import os, re, shutil, socket, subprocess, tempfile, unittest
os.environ["LEAN_DEV_FLOW_LOG"] = "off"   # the hooks run by these tests do not count as real use

LANE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills", "lean-dev-flow", "scripts", "lane.sh")
ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}


class Lane(unittest.TestCase):
    def setUp(self):
        self.top = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.top, True)
        self.repo = self.top + "/my app"
        os.makedirs(self.repo + "/node_modules/x")
        self.sh("echo 1 > node_modules/x/i.js; echo node_modules/ > .gitignore; git init -q -b main && git add -A && git commit -qm base")

    def sh(self, cmd, want=0, cwd=None):
        r = subprocess.run(cmd, shell=True, cwd=cwd or self.repo, env={**ENV, "LANE_ROOT": self.top + "/lanes", "LANE": LANE},
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, want, cmd + "\n" + r.stdout + r.stderr)
        return r.stdout + r.stderr

    def new(self, args):
        out = self.sh('bash "$LANE" new ' + args)
        return [dict(re.findall(r"^  (\w+): +(.+?)(?: \(.*)?$", b, re.M)) for b in re.split(r"(?m)^lane ", out)[1:]]

    def work(self, lane, name="f"):
        self.sh("echo x > %s && git add -A && git commit -qm work" % name, cwd=lane["worktree"])

    def test_nothing_is_shared(self):
        a, b = self.new("main a b")
        c, = self.new("main c")            # ports are still taken when no server runs yet
        for key in ("worktree", "branch", "temp", "port"):
            self.assertEqual(len({a[key], b[key], c[key]}), 3, key)
        self.assertTrue(os.path.isdir(a["temp"]))
        self.assertEqual(self.sh("git branch --show-current", cwd=a["worktree"]).strip(), a["branch"])

    def test_a_port_in_use_is_skipped(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            s.listen()
            port = s.getsockname()[1]
            os.environ["LANE_PORT"] = ENV["LANE_PORT"] = str(port)
            self.addCleanup(ENV.pop, "LANE_PORT")
            self.addCleanup(os.environ.pop, "LANE_PORT")
            self.assertGreater(int(self.new("main a")[0]["port"]), port)

    def test_copied_dependencies_leave_the_tree_clean(self):
        self.sh("mv node_modules ../real && ln -s ../real node_modules && echo '/node_modules' >> .git/info/exclude")
        a, = self.new("--copy node_modules main a")
        self.assertTrue(os.path.isfile(a["worktree"] + "/node_modules/x/i.js"))
        self.assertFalse(os.path.islink(a["worktree"] + "/node_modules"))
        self.sh(": > .git/info/exclude")
        self.assertEqual(self.sh("git status --porcelain", cwd=a["worktree"]), "")

    def test_a_copy_that_git_would_see_is_refused(self):
        self.sh("mkdir data && echo 1 > data/f")
        for path in ("data", "missing", "../lanes", "/etc", ".gitignore"):
            self.sh('bash "$LANE" new --copy %s main a' % path, 1)
            self.assertNotIn("lane-a", self.sh("git branch"), path)

    def test_clean_up_refuses_to_lose_work(self):
        for say, do in (("uncommitted", "echo x > new"), ("uncommitted", "echo x >> .gitignore"),
                        ("not merged", "git commit -q --allow-empty -m work"),
                        ("not merged", "git checkout -q --detach && git commit -q --allow-empty -m work")):
            a, = self.new("main a")
            self.sh(do, cwd=a["worktree"])
            self.assertIn(say, self.sh('bash "$LANE" rm a', 1), do)
            self.assertTrue(os.path.isdir(a["worktree"]) and os.path.isdir(a["temp"]))
            self.sh("git worktree remove --force '%s' && git branch -qD lane-a && rm -r '%s'" % (a["worktree"], os.path.dirname(a["temp"])))

    def test_clean_up_after_the_merge(self):
        a, b = self.new("--copy node_modules main a b")
        self.work(a)
        self.work(b, "g")
        self.sh("git merge -q lane-a")
        out = self.sh('bash "$LANE" rm a b', 1)          # b stays, a goes
        self.assertIn("removed a", out)
        self.assertFalse(os.path.exists(os.path.dirname(a["temp"])))
        self.assertTrue(os.path.isdir(b["worktree"]))
        self.assertEqual(self.sh("git branch --format='%(refname:short)'").split(), ["lane-b", "main"])
        self.sh('bash "$LANE" rm nosuch', 1)

    def test_a_plan_must_say_what_will_be_asked(self):
        out = self.sh('bash "$LANE" new main z')
        self.assertIn("no --plan", out)
        self.assertRegex(out, r"/references/acceptance\.md\)")
        self.assertTrue(os.path.isfile(re.search(r"(/\S+/acceptance\.md)", out).group(1)))
        for text in ("# Plan\n\n## 驗收題目\n\n## Next\n- not here\n", "# Plan\n- a list, no section\n"):
            with open(self.top + "/plan.md", "w") as f:
                f.write(text)
            self.assertIn("驗收題目", self.sh('bash "$LANE" new --plan ../plan.md main a', 1))
            self.assertNotIn("lane-a", self.sh("git branch"))
        self.sh('bash "$LANE" new --plan ../nosuch.md main a', 1)
        with open(self.top + "/plan.md", "w") as f:
            f.write("# Plan\n\n## 驗收題目\n\n1. Does a reader who follows the guide lose data?\n")
        a, = self.new("--plan ../plan.md --copy node_modules main a")
        self.assertIn(self.top + "/plan.md", a["done"])

    def test_wrong_input_makes_nothing(self):
        self.new("main a")
        for args in ("main b a", "main b b", "main ../b", "nosuch b", "main", ""):
            self.sh('bash "$LANE" new ' + args, 1)
            self.assertNotIn("lane-b", self.sh("git branch"), args)


    def test_overlap_names_the_files_two_lanes_change(self):
        a, b, c = self.new("main a b c")
        self.assertEqual(self.sh('bash "$LANE" overlap'), "")
        self.work(a, "shared")
        self.work(b, "shared")
        self.work(b, "only-b")
        self.sh("echo y > g && git add g && git commit -qm main")     # main moving on changes nothing
        out = self.sh('bash "$LANE" overlap', 1)
        self.assertRegex(out, r"(?m)^shared: a b$")
        self.assertNotIn("only-b", out)
        self.assertNotIn("g:", out)
        self.sh("echo z > only-b", cwd=c["worktree"])                  # uncommitted work counts too
        self.assertRegex(self.sh('bash "$LANE" overlap', 1), r"(?m)^only-b: b c$")

    def test_report_file_lives_in_the_lane(self):
        a, = self.new("main a")
        self.assertTrue(os.path.isfile(a["report"]))
        self.assertEqual(os.path.getsize(a["report"]), 0)
        self.assertTrue(a["report"].startswith(self.top + "/lanes/"))
        self.assertFalse(a["report"].startswith(a["worktree"]))

    def test_review_focus_is_a_plan_section_too(self):
        with open(self.top + "/plan.md", "w") as f:
            f.write("# Plan\n\n## Review Focus\n\n- Does a reader lose data?\n")
        a, = self.new("--plan ../plan.md main a")
        self.assertIn(self.top + "/plan.md", a["done"])

    def reviewed(self, lane, counts=(0, 0, 0), name="lane-a"):
        sha = self.sh("git rev-parse " + name).strip()
        path = os.path.join(os.path.dirname(lane["report"]), "review-%s.md" % sha[:12])
        with open(path, "w") as f:
            f.write("擋合併 %d\n應修 %d\n小問題 %d\n\n## 擋合併\n無\n" % counts)
        return path

    def test_the_block_gives_mutate_by_its_full_path(self):
        a, = self.new("main a")
        path = a["mutate"].split()[1]
        self.assertTrue(os.path.isabs(path) and os.path.isfile(path), a["mutate"])

    def test_a_failed_merge_without_a_conflict_says_why(self):
        a, = self.new("main a")
        self.work(a)
        self.reviewed(a)
        out = self.sh('env -u GIT_AUTHOR_NAME -u GIT_AUTHOR_EMAIL -u GIT_COMMITTER_NAME -u GIT_COMMITTER_EMAIL '
                      'GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=user.useConfigOnly GIT_CONFIG_VALUE_0=true '
                      'bash "$LANE" merge a', 1)   # no identity: the merge commit cannot be made
        self.assertIn("failed without a conflict", out)
        self.assertNotIn("conflicts with", out)
        self.assertNotIn("lane-a", self.sh("git branch --merged main"))

    def test_no_review_no_merge(self):
        a, = self.new("main a")
        self.work(a)
        out = self.sh('bash "$LANE" merge a', 1)
        self.assertIn("lane.sh review a", out)
        self.assertNotIn("lane-a", self.sh("git branch --merged main"))
        block = self.sh('bash "$LANE" review a')
        sha = self.sh("git rev-parse lane-a").strip()
        self.assertIn("review-%s.md" % sha[:12], block)
        self.assertIn("擋合併 N", block)

    def test_a_blocking_finding_stops_the_merge(self):
        a, = self.new("main a")
        self.work(a)
        for counts in ((1, 0, 0), (2, 3, 4), (10, 0, 0)):
            self.reviewed(a, counts)
            self.assertIn("擋合併", self.sh('bash "$LANE" merge a', 1))
            self.assertNotIn("lane-a", self.sh("git branch --merged main"))
        for text in ("看起來沒問題\n", "擋合併 0 應修 0\n", "應修 0\n擋合併 0\n小問題 0\n", "擋合併 01x\n應修 0\n小問題 0\n", ""):
            with open(self.reviewed(a), "w") as f:
                f.write(text)
            self.sh('bash "$LANE" merge a', 1)
        self.reviewed(a, (0, 2, 5))
        out = self.sh('bash "$LANE" merge a')
        self.assertIn("lane-a", self.sh("git branch --merged main"))
        self.assertIn("lane.sh rm a", out)

    def test_a_fix_voids_the_old_review(self):
        a, = self.new("main a")
        self.work(a)
        first = self.sh("git rev-parse lane-a").strip()
        self.reviewed(a, (1, 0, 0))
        self.work(a, "fix")
        self.sh('bash "$LANE" merge a', 1)
        block = self.sh('bash "$LANE" review a')
        self.assertIn(first[:12] + "..", block)              # only what is new since the review
        self.reviewed(a)
        self.work(a, "late")                                 # a commit after the review voids it again
        self.sh('bash "$LANE" merge a', 1)
        self.reviewed(a)
        self.sh('bash "$LANE" merge a')

    def test_a_conflict_leaves_nothing_behind(self):
        a, = self.new("main a")
        self.work(a, "shared")
        self.reviewed(a)
        self.sh("echo other > shared && git add -A && git commit -qm main")
        before = self.sh("git rev-parse HEAD")
        out = self.sh('bash "$LANE" merge --no-review typo a', 1)
        self.assertIn("shared", out)
        self.assertEqual(self.sh("git rev-parse HEAD"), before)
        self.assertEqual(self.sh("git status --porcelain"), "")
        self.assertFalse(os.path.exists(os.path.join(self.repo, ".git", "MERGE_HEAD")))
        lanes = os.path.dirname(os.path.dirname(a["report"]))
        self.assertFalse(os.path.exists(lanes + "/unreviewed.log"))   # nothing merged, nothing to record

    def test_no_review_is_recorded_after_the_merge(self):
        a, b = self.new("main a b")
        self.work(a)
        self.sh('bash "$LANE" merge --no-review', 1)
        self.sh('bash "$LANE" merge --no-review "" a', 1)
        out = self.sh('bash "$LANE" merge --no-review "README wording" a')
        self.assertIn("lane.sh rm a", out)
        lanes = os.path.dirname(os.path.dirname(a["report"]))
        with open(lanes + "/unreviewed.log") as f:
            log = f.read()
        self.assertIn("README wording", log)
        self.assertIn(self.sh("git rev-parse lane-a").strip()[:12], log)
        self.assertIn("lane-a", self.sh("git branch --merged main"))

    def test_merge_refuses_unfinished_work(self):
        a, = self.new("main a")
        self.work(a)
        self.reviewed(a)
        self.sh("echo y > a-new", cwd=a["worktree"])
        self.assertIn("uncommitted", self.sh('bash "$LANE" merge a', 1))
        self.sh("rm a-new", cwd=a["worktree"])
        self.sh("echo y >> .gitignore")
        self.assertIn("uncommitted", self.sh('bash "$LANE" merge a', 1))
        self.sh("git checkout .gitignore")
        self.sh('bash "$LANE" merge nosuch', 1)
        self.assertNotIn("lane-a", self.sh("git branch --merged main"))
        self.sh('bash "$LANE" merge a')

    def test_status_says_what_to_do_next(self):
        a, b, c = self.new("main a b c")
        self.work(a)
        self.reviewed(a)
        self.sh('bash "$LANE" merge a')
        self.work(b, "g")
        out = self.sh('bash "$LANE" status')
        self.assertRegex(out, r"(?m)^a .*lane\.sh rm a")
        self.assertRegex(out, r"(?m)^b .*lane\.sh review b")
        self.assertRegex(out, r"(?m)^c .*no commit")
        lanes = os.path.dirname(os.path.dirname(a["report"]))
        self.assertTrue(os.path.isfile(lanes + "/status.md"))
        self.sh('bash "$LANE" rm a')
        self.assertNotRegex(self.sh('bash "$LANE" status'), r"(?m)^a ")

    def test_new_marks_the_repository(self):
        a, = self.new("main a")
        with open(os.path.join(self.repo, ".git", "lean-dev-flow-lanes")) as f:
            self.assertEqual(f.read().strip(), os.path.dirname(os.path.dirname(a["report"])))


if __name__ == "__main__":
    unittest.main()
