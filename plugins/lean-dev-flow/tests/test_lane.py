#!/usr/bin/env python3
"""python3 test_lane.py: lane.sh in a small repository; what must never happen is that work is deleted."""
import json, os, re, shutil, socket, subprocess, tempfile, time, unittest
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
        if "--plan" not in args and "--no-plan" not in args:
            args = "--no-plan test " + args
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
            self.sh('bash "$LANE" new --no-plan test --copy %s main a' % path, 1)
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
        out = self.sh('bash "$LANE" new main z', 1)
        self.assertIn("no --plan", out)
        self.assertIn("--no-plan WHY", out)
        self.assertRegex(out, r"/references/acceptance\.md\)")
        self.assertTrue(os.path.isfile(re.search(r"(/\S+/acceptance\.md)", out).group(1)))
        with open(self.top + "/plan.md", "w") as f:
            f.write("# Plan\n\n## 驗收題目\n\n1. q\n")
        for args in ('--no-plan "" main z', '--no-plan " " main z', "--no-plan main z", '--plan ../plan.md --no-plan why main z'):
            self.sh('bash "$LANE" new ' + args, 1)
        self.assertNotIn("lane-z", self.sh("git branch"))
        self.assertFalse(os.path.exists(self.top + "/lanes") and any(
            os.path.isdir(os.path.join(d, "z")) for d in (os.path.join(self.top + "/lanes", x) for x in os.listdir(self.top + "/lanes"))))
        z, = self.new('--no-plan "a spike, thrown away" main z')
        self.assertNotIn("done", z)
        self.assertIn("z without a plan: a spike, thrown away", self.read(self.lanes(z) + "/unreviewed.log"))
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
            self.sh('bash "$LANE" new --no-plan test ' + args, 1)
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
        self.assertNotIn("without review", self.read(lanes + "/unreviewed.log"))   # nothing merged, nothing to record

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

    # dev.json, decisions, the check before a merge, merges by hand, the same file in conflict twice

    def dev(self, data):
        with open(self.repo + "/dev.json", "w") as f:
            f.write(data if isinstance(data, str) else json.dumps(data))

    def read(self, path):
        with open(path, encoding="utf-8") as f:
            return f.read()

    def lanes(self, lane):
        return os.path.dirname(os.path.dirname(lane["report"]))

    def head(self):
        return self.sh("git rev-parse HEAD").strip()

    def test_usage_names_every_command(self):
        out = self.sh('bash "$LANE"', 1)
        with open(LANE, encoding="utf-8") as f:
            commands = re.search(r"(?m)^case \$\{1:-\} in (.*)$", f.read()).group(1)
        for name in re.findall(r"(\w+)\) shift", commands):
            self.assertRegex(out, r"(?m)^lane\.sh %s\b" % name, name)

    def test_decide_names_the_file_by_its_title(self):
        out = self.sh('bash "$LANE" decide "Retry: 每 5 分鐘 / once?" --affects src/a.py task-3')
        path = out.strip()
        self.assertEqual(path, self.repo + "/docs/decisions/Retry-每-5-分鐘-once.md")
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
        self.assertEqual(lines[:2], ["待決定", "affects: src/a.py task-3"])
        self.assertEqual(self.sh("git diff --cached --name-only"), "")
        again = self.sh('bash "$LANE" decide "Retry: 每 5 分鐘 / once?"', 1)
        self.assertIn("exists already", again)
        self.assertEqual(os.listdir(self.repo + "/docs/decisions"), ["Retry-每-5-分鐘-once.md"])   # no numbered copy
        with open(path, encoding="utf-8") as f:
            self.assertEqual(f.read().splitlines()[1], "affects: src/a.py task-3")                 # not overwritten
        long = self.sh('bash "$LANE" decide "%s"' % ("x" * 59 + " yz" + "w" * 10)).strip()
        self.assertEqual(os.path.basename(long), "x" * 59 + ".md")                                  # 60 at most, no - at the end
        self.sh('bash "$LANE" decide "?! /"', 1)
        self.sh('bash "$LANE" decide', 1)
        self.dev({"decisions": "notes/choices/"})
        self.assertEqual(self.sh('bash "$LANE" decide "B"').strip(), self.repo + "/notes/choices/B.md")
        for bad in ("../out", "/abs", "a/../../b"):
            self.dev({"decisions": bad})
            self.sh('bash "$LANE" decide "C"', 1)
            self.assertFalse(os.path.exists(self.top + "/out/C.md"), bad)

    def test_two_decides_at_once_make_one_file(self):
        runs = [subprocess.Popen('bash "$LANE" decide "same"', shell=True, cwd=self.repo, text=True,
                                 env={**ENV, "LANE_ROOT": self.top + "/lanes", "LANE": LANE},
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE) for _ in range(2)]
        outs = [(r.wait(),) + r.communicate() for r in runs]
        self.assertEqual(sorted(c for c, _, _ in outs), [0, 1], outs)

    def test_new_lists_only_the_decided(self):
        self.sh("mkdir -p docs/decisions")
        for name, first in (("open", "待決定"), ("chosen", "已決定：每項一檔"), ("ascii", "已決定: plain colon"),
                            ("done", "已實作 abc123"), ("quoted", "說明 已決定：不是第一個字")):
            with open(self.repo + "/docs/decisions/%s.md" % name, "w", encoding="utf-8") as f:
                f.write(first + "\naffects: x\n")
        with open(self.repo + "/docs/decisions/chosen.txt", "w", encoding="utf-8") as f:
            f.write("已決定：not a decision file\n")
        self.sh("git add -A && git commit -qm decisions")
        a, b = self.new("main a b")
        for lane in (a, b):
            listed = lane["decisions"].split()
            want = [lane["worktree"] + "/docs/decisions/%s.md" % n for n in ("ascii", "chosen")]
            self.assertEqual(sorted(listed), want)
            self.assertTrue(all(os.path.isfile(p) for p in listed))
            with open(os.path.dirname(lane["report"]) + "/decisions") as f:
                self.assertEqual(sorted(f.read().split("\n")[:-1]), want)

    def test_no_decision_says_none_and_writes_no_file(self):
        self.sh("mkdir -p docs/decisions && printf '待決定\\n' > docs/decisions/x.md && git add -A && git commit -qm d")
        a, = self.new("main a")
        self.assertEqual(a["decisions"], "none")
        self.assertFalse(os.path.exists(os.path.dirname(a["report"]) + "/decisions"))

    def test_a_decision_not_committed_stops_new(self):
        self.sh('bash "$LANE" decide "pick one"')
        self.sh("sed -i '1s/.*/已決定：A/' docs/decisions/pick-one.md")
        out = self.sh('bash "$LANE" new --no-plan test main a', 1)
        self.assertIn("pick-one.md", out)
        self.assertNotIn("lane-a", self.sh("git branch"))
        self.sh("git add -A && git commit -qm d")
        a, = self.new("main a")
        self.assertTrue(a["decisions"].endswith("/docs/decisions/pick-one.md "), a["decisions"])

    def test_a_dev_json_that_cannot_be_read_stops(self):
        for data in ("{not json", "[1]", {"decisions": 3}, {"decisions": ""}):
            self.dev(data)
            self.sh('bash "$LANE" new --no-plan test main a', 1)
            self.assertNotIn("lane-a", self.sh("git branch"), data)

    def test_a_failed_check_merges_nothing(self):
        self.dev({"check": "pwd > ../where; echo run >> ../count; echo check-output; test ! -e ../fail"})
        a, b = self.new("main a b")
        self.work(a)
        self.work(b, "g")
        self.reviewed(a)
        self.reviewed(b, name="lane-b")
        open(self.lanes(b) + "/b/fail", "w").close()
        before = self.head()
        out = self.sh('bash "$LANE" merge a b', 1)
        self.assertIn("check failed", out)
        self.assertIn("check-output", out)                     # the end of the output
        self.assertEqual(self.head(), before)
        self.assertEqual(self.sh("git status --porcelain --untracked-files=no"), "")
        self.assertFalse(os.path.exists(self.lanes(a) + "/merges.log"))
        sha = lambda n: self.sh("git rev-parse lane-" + n).strip()[:12]
        self.assertTrue(os.path.isfile(self.lanes(a) + "/a/check-%s.ok" % sha("a")))
        self.assertFalse(os.path.exists(self.lanes(a) + "/b/check-%s.ok" % sha("b")))
        with open(self.lanes(a) + "/a/where") as f:
            self.assertEqual(f.read().strip(), a["worktree"])   # run in the lane, not here
        os.remove(self.lanes(b) + "/b/fail")
        out = self.sh('bash "$LANE" merge a b')
        self.assertIn("passed before", out)
        count = lambda n: self.read(self.lanes(a) + "/%s/count" % n).count("run")
        self.assertEqual((count("a"), count("b")), (1, 2))      # a's pass of the same head is not run again
        with open(self.lanes(a) + "/a/check-%s.ok" % sha("a")) as f:
            self.assertEqual(f.readline().strip(), json.loads(self.read(self.repo + "/dev.json"))["check"])
        self.assertIn("lane-b", self.sh("git branch --merged main"))

    def test_a_changed_check_runs_again(self):
        self.dev({"check": "echo run >> ../count"})
        a, = self.new("main a")
        self.work(a)
        self.reviewed(a)
        head = self.sh("git rev-parse lane-a").strip()[:12]
        with open(self.lanes(a) + "/a/check-%s.ok" % head, "w") as f:
            f.write("an older command\n2020\n")
        self.dev({"check": "echo run >> ../count; false"})
        self.sh('bash "$LANE" merge a', 1)
        self.assertNotIn("lane-a", self.sh("git branch --merged main"))

    def test_no_check_is_recorded(self):
        self.dev({"check": "false"})
        a, = self.new("main a")
        self.work(a)
        self.reviewed(a)
        self.sh('bash "$LANE" merge a', 1)
        self.assertIn("needs a reason", self.sh('bash "$LANE" merge --no-check "" a', 1))
        self.sh('bash "$LANE" merge --no-check "docs only" a')
        with open(self.lanes(a) + "/unreviewed.log") as f:
            log = f.read()
        self.assertIn("without check: docs only", log)
        self.assertNotIn("without review", log)

    def test_check_settings_that_cannot_be_read_stop_the_merge(self):
        a, = self.new("main a")
        self.work(a)
        self.reviewed(a)
        for data in ("{not json", {"check": 1}, {"check": " "}, {"check": None}):
            self.dev(data)
            self.sh('bash "$LANE" merge a', 1)
            self.assertNotIn("lane-a", self.sh("git branch --merged main"), data)
        os.remove(self.repo + "/dev.json")
        self.assertIn("check:   none (no check in dev.json)", self.sh('bash "$LANE" merge a'))
        self.assertFalse(os.path.isdir(self.lanes(a) + "/merge.lock"))

    def test_a_commit_during_the_check_stops_the_merge(self):
        self.dev({"check": "git commit -q --allow-empty -m late"})
        a, = self.new("main a")
        self.work(a)
        self.reviewed(a)
        before = self.head()
        self.assertIn("while the check ran", self.sh('bash "$LANE" merge a', 1))
        self.assertEqual(self.head(), before)
        self.assertEqual([f for f in os.listdir(self.lanes(a) + "/a") if f.endswith(".ok")], [])

    def test_two_merges_at_once_merge_once(self):
        self.dev({"check": "sleep 1"})
        a, = self.new("main a")
        self.work(a)
        self.reviewed(a)
        runs = [subprocess.Popen('bash "$LANE" merge a', shell=True, cwd=self.repo, text=True,
                                 env={**ENV, "LANE_ROOT": self.top + "/lanes", "LANE": LANE},
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT) for _ in range(2)]
        outs = [(r.wait(), r.stdout.read()) for r in runs]
        for r in runs:
            r.stdout.close()
        self.assertEqual(sorted(c for c, _ in outs), [0, 1], outs)
        self.assertIn("another lane.sh merge", [o for c, o in outs if c][0])
        self.assertEqual(self.sh("git rev-list --merges --count HEAD").strip(), "1")
        with open(self.lanes(a) + "/merges.log") as f:
            self.assertEqual(len(f.readlines()), 1)

    def test_status_names_merges_by_hand(self):
        a, b, c = self.new("main a b c")
        for lane, name in ((a, "f"), (b, "g"), (c, "h")):
            self.work(lane, name)
        self.reviewed(b, name="lane-b")
        self.sh("git merge -q --no-ff --no-edit lane-a")
        self.sh('bash "$LANE" merge b')
        self.sh("git checkout -q -b other && echo o > o && git add o && git commit -qm o && git checkout -q main")
        self.sh("git merge -q --no-ff --no-edit other")                     # not a lane
        self.sh("git merge -q --no-ff -m 'quick fix' lane-c")               # a lane branch, its name not in the message
        out = self.sh('bash "$LANE" status')
        hand = out.split("merged by hand", 1)[1]
        self.assertIn("Merge branch 'lane-a'", hand)
        self.assertIn("quick fix", hand)
        self.assertNotIn("Merge lane-b", hand)
        self.assertNotIn("other", hand)
        self.assertNotIn("fast-forward", hand)                               # a merge commit is named once
        with open(self.lanes(a) + "/merges.log") as f:
            self.assertIn(self.sh("git rev-parse HEAD~2").strip(), f.read())  # lane.sh's own merge is kept

    def test_status_quiet_without_merges_by_hand_and_names_uncommitted_files(self):
        a, = self.new("main a")
        self.work(a)
        self.reviewed(a)
        self.sh('bash "$LANE" merge a')
        out = self.sh('bash "$LANE" status')
        self.assertNotIn("merged by hand", out)
        self.assertNotIn("uncommitted changes to tracked", out)
        self.sh("echo y >> .gitignore && echo new > untracked")
        out = self.sh('bash "$LANE" status')
        self.assertRegex(out, r"uncommitted changes to tracked files[^\n]*\n   M \.gitignore")
        self.assertNotIn("untracked", out)

    def test_merges_before_the_lanes_kept_a_log_are_not_named(self):
        self.sh("git checkout -q -b lane-old && echo o > o && git add o && git commit -qm o && git checkout -q main")
        self.sh("GIT_COMMITTER_DATE='2001-01-01T00:00:00' git merge -q --no-ff --no-edit lane-old && git branch -qD lane-old")
        self.new("main a")
        self.assertNotIn("merged by hand", self.sh('bash "$LANE" status'))

    def test_lanes_made_before_merges_log_start_counting_at_status(self):
        a, = self.new("main a")
        self.work(a)
        os.remove(self.lanes(a) + "/since")                 # lanes made by an older lane.sh
        self.assertNotIn("merged by hand", self.sh('bash "$LANE" status'))
        self.sh("GIT_COMMITTER_DATE='2099-01-01T00:00:00' git merge -q --no-ff --no-edit lane-a")
        self.assertIn("merged by hand", self.sh('bash "$LANE" status'))

    def test_a_decision_named_in_cjk_is_listed(self):
        path = self.sh('bash "$LANE" decide "中文 標題"').strip()
        self.assertEqual(os.path.basename(path), "中文-標題.md")
        self.sh("sed -i '1s/.*/已決定：選A/' '%s'" % path)
        with open(self.repo + "/docs/decisions/長.md", "w", encoding="utf-8") as f:   # longer than a pipe holds
            f.write("已決定：長的\naffects: x\n" + "字" * 200_000 + "\n")
        self.sh("git add -A && git commit -qm d")
        a, = self.new("main a")
        want = sorted(a["worktree"] + "/docs/decisions/" + n for n in ("中文-標題.md", "長.md"))
        self.assertEqual(sorted(a["decisions"].split()), want)
        self.assertEqual(sorted(self.read(os.path.dirname(a["report"]) + "/decisions").splitlines()), want)

    def test_a_json_py_in_the_checkout_is_not_imported(self):
        for name in ("json", "re"):
            with open(self.repo + "/%s.py" % name, "w") as f:
                f.write("open(%r, 'w').write('ran')\nraise SystemExit('PWNED')\n" % (self.top + "/pwned"))
        self.sh("git add -A && git commit -qm planted")
        self.dev({"check": "true", "decisions": "notes"})
        self.assertTrue(self.sh('bash "$LANE" decide "t"').strip().endswith("/notes/t.md"))
        a, = self.new("main a")
        self.work(a)
        self.reviewed(a)
        self.assertNotIn("PWNED", self.sh('bash "$LANE" merge a'))
        self.assertFalse(os.path.exists(self.top + "/pwned"))

    def test_the_check_runs_on_the_head_that_is_merged(self):
        self.dev({"check": "echo run >> ../count"})
        a, = self.new("main a")
        self.work(a)
        self.work(a, "g")
        self.reviewed(a)
        tree, count = a["worktree"], self.lanes(a) + "/a/count"
        for move in ("git checkout -q --detach HEAD~1", "git checkout -q --detach", "git checkout -q -b other"):
            self.sh(move, cwd=tree)
            out = self.sh('bash "$LANE" merge a', 1)
            self.assertIn("nothing merged", out, move)
            self.assertFalse(os.path.exists(count), move)                 # refused before the check ran
            self.assertNotIn("lane-a", self.sh("git branch --merged main"), move)
            self.sh("git checkout -q lane-a", cwd=tree)
        self.dev({"check": "git checkout -q --detach HEAD~1"})          # moved by the check itself
        out = self.sh('bash "$LANE" merge a', 1)
        self.assertIn("after the check", out)
        self.assertEqual([f for f in os.listdir(self.lanes(a) + "/a") if f.endswith(".ok")], [])
        self.assertNotIn("lane-a", self.sh("git branch --merged main"))
        self.sh("git checkout -q lane-a", cwd=tree)
        self.dev({"check": "echo run >> ../count"})
        self.sh('bash "$LANE" merge a')
        self.assertIn("lane-a", self.sh("git branch --merged main"))

    def test_a_check_python_cannot_print_stops_the_merge(self):
        a, = self.new("main a")
        self.work(a)
        self.reviewed(a)
        self.dev('{"check": "echo \\ud800"}')                          # a lone surrogate: valid JSON, not UTF-8
        out = self.sh('bash "$LANE" merge a', 1)
        self.assertNotIn("check:   none", out)
        self.assertIn("dev.json", out)
        self.assertNotIn("lane-a", self.sh("git branch --merged main"))

    def test_a_python_that_fails_is_not_a_missing_check(self):
        a, = self.new("main a")
        self.work(a)
        self.reviewed(a)
        self.dev({"check": "true"})
        os.makedirs(self.top + "/bin")
        with open(self.top + "/bin/python3", "w") as f:                      # as a traceback ends: exit 1
            f.write("#!/bin/sh\necho 'Traceback (most recent call last):' >&2\nexit 1\n")
        os.chmod(self.top + "/bin/python3", 0o755)
        out = self.sh('PATH="%s/bin:$PATH" bash "$LANE" merge a' % self.top, 1)
        self.assertNotIn("check:   none", out)
        self.assertNotIn("lane-a", self.sh("git branch --merged main"))

    def test_merge_starts_the_log_of_merges_by_hand(self):
        a, b = self.new("main a b")
        self.work(a)
        self.work(b, "g")
        self.reviewed(a)
        os.remove(self.lanes(a) + "/since")                              # lanes made by an older lane.sh
        self.sh('bash "$LANE" merge a')
        since = self.read(self.lanes(a) + "/since").strip()
        self.sh("GIT_COMMITTER_DATE='@%s +0000' git merge -q --no-ff --no-edit lane-b" % since)
        time.sleep(1.1)                                                  # status, if it started the log, would start it later
        self.assertIn("Merge branch 'lane-b'", self.sh('bash "$LANE" status').split("merged by hand", 1)[1])

    def test_a_fast_forward_by_hand_is_named(self):
        a, b, c = self.new("main a b c")
        self.work(a)
        self.work(b, "g")
        self.sh("git merge -q --ff-only lane-a")                          # no merge commit
        out = self.sh('bash "$LANE" status')
        self.assertIn("lane-a fast-forward", out.split("merged by hand", 1)[1])
        self.assertNotIn("lane-b", out.split("merged by hand", 1)[1])
        self.assertNotIn("lane-c", out.split("merged by hand", 1)[1])    # no commit: its tip is the base

    # lane_setup and lane_probe, a plan review, the retro

    def lane_root(self):
        return self.read(self.repo + "/.git/lean-dev-flow-lanes").strip()

    def nothing_made(self, *names):
        self.assertEqual(self.sh("git branch --format='%(refname:short)'").split(), ["main"])
        self.assertEqual(len(self.sh("git worktree list").splitlines()), 1)
        root = self.lane_root()
        for n in names:
            self.assertFalse(os.path.exists(os.path.join(root, n)), n)

    def test_setup_runs_in_every_worktree_at_once_and_the_probe_once(self):
        # each setup waits until all three have started: run one after another, the first would give up
        self.dev({"lane_setup": "pwd > ../setup; touch ../../started-$(basename $(dirname $PWD)); "
                                "for i in $(seq 50); do [ $(ls ../../ | grep -c ^started-) = 3 ] && exit 0; sleep 0.1; done; exit 1",
                  "lane_probe": "pwd >> ../../probe"})
        lanes = self.new("main a b c")
        root = self.lanes(lanes[0])
        for lane in lanes:
            self.assertEqual(self.read(os.path.dirname(lane["report"]) + "/setup").strip(), lane["worktree"])
            self.assertEqual(lane["setup"], "ran in this worktree: " + json.loads(self.read(self.repo + "/dev.json"))["lane_setup"])
            self.assertTrue(lane["probe"].startswith("passed: "), lane)
        self.assertEqual(self.read(root + "/probe").splitlines(), [lanes[0]["worktree"]])

    def test_no_setup_says_none(self):
        a, = self.new("main a")
        self.assertEqual((a["setup"], a["probe"]), ("none", "none"))
        out = self.sh('bash "$LANE" new --no-plan t main b')
        self.assertIn("setup:   none (no lane_setup in dev.json)", out)
        self.assertIn("probe:   none (no lane_probe in dev.json)", out)

    def test_a_failed_setup_keeps_no_lane(self):
        x, = self.new("main x")                                            # made before: left alone
        self.dev({"lane_setup": "for i in $(seq 30); do echo out-$i; done; [ $(basename $(dirname $PWD)) != b ]",
                  "lane_probe": "echo probed >> ../../probe"})
        r = subprocess.run('bash "$LANE" new --no-plan t --copy node_modules main a b c', shell=True, cwd=self.repo,
                           env={**ENV, "LANE_ROOT": self.top + "/lanes", "LANE": LANE}, capture_output=True, text=True)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertEqual(r.stdout, "")                                      # no block
        self.assertIn("lane_setup in lane b failed", r.stderr)
        self.assertNotIn("lane a failed", r.stderr)
        self.assertIn("out-30", r.stderr)
        self.assertIn("out-11", r.stderr)
        self.assertNotIn("out-10\n", r.stderr)                              # the last 20 lines only
        self.assertFalse(os.path.exists(self.lanes(x) + "/probe"))           # no probe after a failed setup
        self.assertEqual(sorted(self.sh("git branch --format='%(refname:short)'").split()), ["lane-x", "main"])
        self.assertEqual(len(self.sh("git worktree list").splitlines()), 2)
        for n in "abc":
            self.assertFalse(os.path.exists(self.lanes(x) + "/" + n), n)
        self.assertTrue(os.path.isdir(x["worktree"]))
        self.assertNotIn("without a plan: t", self.read(self.lanes(x) + "/unreviewed.log").split("\n", 1)[1])

    def test_a_failed_probe_keeps_no_lane(self):
        self.dev({"lane_setup": "echo set > ../setup", "lane_probe": "echo the-tool-is-missing; exit 3"})
        out = self.sh('bash "$LANE" new --no-plan t main a b', 1)
        self.assertIn("lane_probe in lane a failed", out)
        self.assertIn("the-tool-is-missing", out)
        self.assertNotIn("worktree:", out)
        self.nothing_made("a", "b")

    def test_setup_settings_that_cannot_be_read_make_nothing(self):
        for data in ({"lane_setup": 1}, {"lane_probe": ""}, "{not json"):
            self.dev(data)
            self.sh('bash "$LANE" new --no-plan t main a', 1)
            self.assertNotIn("lane-a", self.sh("git branch"), data)

    def test_a_failure_while_making_lanes_removes_them_all(self):
        # git runs post-checkout in each new worktree; failing it for the second lane fails its git worktree add
        self.sh("printf '#!/bin/sh\\ncase $PWD in */b/tree) exit 1;; esac\\n' > .git/hooks/post-checkout && chmod +x .git/hooks/post-checkout")
        out = self.sh('bash "$LANE" new --no-plan t main a b c', 1)
        self.assertIn("lane b: git worktree add failed", out)
        self.assertNotIn("worktree:", out)
        self.nothing_made("a", "b", "c")

    def test_two_news_of_one_name_at_once_keep_one_lane(self):
        self.dev({"lane_setup": "sleep 0.5"})
        runs = [subprocess.Popen('bash "$LANE" new --no-plan t main a', shell=True, cwd=self.repo, text=True,
                                 env={**ENV, "LANE_ROOT": self.top + "/lanes", "LANE": LANE},
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT) for _ in range(2)]
        outs = [(r.wait(), r.stdout.read()) for r in runs]
        for r in runs:
            r.stdout.close()
        self.assertEqual(sorted(c for c, _ in outs), [0, 1], outs)
        a = dict(re.findall(r"^  (\w+): +(.+?)(?: \(.*)?$", [o for c, o in outs if c == 0][0], re.M))
        self.assertTrue(os.path.isdir(a["worktree"]) and os.path.isfile(a["report"]), outs)
        self.assertEqual(self.sh("git branch --show-current", cwd=a["worktree"]).strip(), "lane-a")

    def guard(self, kind, prompt):
        """the plugin's real dispatch_guard: does it refuse this brief?"""
        hook = os.path.join(os.path.dirname(LANE), "..", "..", "..", "hooks", "dispatch_guard.py")
        call = {"session_id": "s", "transcript_path": self.top + "/none.jsonl", "tool_name": "Agent", "cwd": self.top,
                "tool_input": {"subagent_type": kind, "prompt": prompt, "description": "x"}}
        os.makedirs(self.top + "/config", exist_ok=True)
        r = subprocess.run(["python3", hook], input=json.dumps(call), capture_output=True, text=True,
                           env={**os.environ, "TMPDIR": self.top, "CLAUDE_CONFIG_DIR": self.top + "/config", "LEAN_DEV_FLOW_DISPATCH": ""})
        self.assertEqual(r.returncode, 0, r.stderr)
        return "簡報沒有" in r.stdout

    def test_a_plan_review_block(self):
        with open(self.top + "/plan.md", "w") as f:
            f.write("# Plan\n")
        out = self.sh('bash "$LANE" review --plan ../plan.md first')
        root = self.lane_root()
        self.assertEqual(out.splitlines(), [
            "review plan first (read only: change nothing)",
            "  plan:     %s/plan.md" % self.top,
            "  report:   %s/plan-review-first/review.md (first three lines: 擋合併 N, 應修 N, 小問題 N)" % root])
        self.assertTrue(os.path.isdir(root + "/plan-review-first"))
        self.assertFalse(self.guard("lean-dev-flow:reviewer", out))
        self.assertTrue(self.guard("lean-dev-flow:reviewer", out.replace("report:", "file:")))   # the guard does refuse
        for args in ("../nosuch.md first", "../plan.md ../x", "../plan.md", "../plan.md a b"):
            self.sh('bash "$LANE" review --plan ' + args, 1)
        self.assertFalse(os.path.exists(os.path.dirname(root) + "/x"))
        self.sh("git branch --format='%(refname:short)'")
        self.assertEqual(self.sh("git branch --format='%(refname:short)'").split(), ["main"])

    def retro_copy(self, facts):
        """lane.sh beside a stand-in retro_facts.py (None: none at all)"""
        scripts = self.top + "/plugin/scripts"
        os.makedirs(scripts)
        shutil.copy(LANE, scripts + "/lane.sh")
        if facts is not None:
            with open(scripts + "/retro_facts.py", "w") as f:
                f.write("import os, sys\nopen(%r, 'a').write(repr(sys.argv[1:]) + os.getcwd() + '\\n')\n%s\n"
                        % (self.top + "/facts-args", facts))
        return scripts + "/lane.sh"

    def test_retro_block(self):
        lane = self.retro_copy("open(sys.argv[2], 'w').write('# facts\\n')")
        out = self.sh('bash "%s" retro' % lane)
        root = self.lane_root()
        self.assertFalse(os.path.exists(root + "/since"))                    # no lane.sh new yet: no --since
        self.assertEqual(self.read(self.top + "/facts-args"), "['--out', '%s/retro/facts.md', '--lanes', '%s']%s\n" % (root, root, self.repo))
        last = self.read(root + "/retro/last").strip()
        os.remove(self.top + "/facts-args")
        self.sh('bash "%s" retro' % lane)
        self.assertEqual(self.read(self.top + "/facts-args"),
                         "['--out', '%s/retro/facts.md', '--since', '@%s', '--lanes', '%s']%s\n" % (root, last, root, self.repo))
        lines = out.splitlines()
        self.assertEqual(lines[0], "retro (read only: write nothing but the report)")
        self.assertEqual(lines[1], "  facts:    %s/retro/facts.md (add the coordinator's observations, at most 15 lines, before dispatching)" % root)
        self.assertEqual(lines[2], "  previous: none")
        self.assertRegex(lines[3], r"^  report:   %s/retro/root-cause-\d{8}-\d{4}\.md$" % re.escape(root))
        self.assertRegex(lines[4], r"^dispatch: .*subagent_type lean-dev-flow:retro.*%s/retro/brief-\d{8}-\d{4}\.md$" % re.escape(root))
        brief = self.read(lines[4].split()[-1])
        self.assertEqual(brief.splitlines(), lines[:4])
        self.assertFalse(self.guard("lean-dev-flow:retro", brief))
        for name, age in (("root-cause.md", 300), ("root-cause-20990101-0000.md", 100), ("root-cause-old.md", 200)):
            with open(root + "/retro/" + name, "w") as f:
                f.write("x")
            os.utime(root + "/retro/" + name, (time.time() - age, time.time() - age))
        self.assertIn("  previous: %s/retro/root-cause-20990101-0000.md\n" % root, self.sh('bash "%s" retro' % lane))
        self.sh('bash "%s" retro --since 2020' % lane, 1)

    def test_retro_last_is_the_time_it_began(self):
        # what moves while the facts are made belongs to the next retro: retro/last is not later than the facts began
        lane = self.retro_copy("import time\nopen(%r, 'w').write('%%d' %% time.time())\ntime.sleep(1.5)\n"
                               "open(sys.argv[2], 'w').write('# facts\\n')" % (self.top + "/began"))
        self.sh('bash "%s" retro' % lane)
        self.assertLessEqual(int(self.read(self.lane_root() + "/retro/last")), int(self.read(self.top + "/began")))
        self.assertGreater(int(self.read(self.lane_root() + "/retro/last")), time.time() - 60)

    def test_retro_without_its_facts_prints_no_block(self):
        for facts, say in ((None, "retro_facts.py: no such file"), ("sys.exit('broken')", "retro_facts.py failed"),
                           ("pass", "wrote nothing")):
            lane = self.retro_copy(facts)
            out = self.sh('bash "%s" retro' % lane, 1)
            self.assertIn(say, out)
            self.assertNotIn("report:", out)
            if os.path.isfile(self.repo + "/.git/lean-dev-flow-lanes"):                 # none before the first failure
                self.assertFalse(os.path.exists(self.lane_root() + "/retro/last"), facts)   # the next retro starts earlier
            shutil.rmtree(self.top + "/plugin")

    # lane.sh rm keeps the reports; lane.sh retro reads only what moved since the last retro, in every repository

    def age(self, path, seconds):
        """sets the time of path and every file in it (not below) to seconds ago"""
        t = time.time() - seconds
        for f in [path] + ([os.path.join(path, n) for n in os.listdir(path)] if os.path.isdir(path) else []):
            os.utime(f, (t, t))

    def archived(self, root):
        return sorted(os.listdir(root + "/archive")) if os.path.isdir(root + "/archive") else []

    def test_rm_keeps_the_reports_in_archive(self):
        a, b = self.new("main a b")
        self.work(a)
        self.work(b, "g")
        da, root = os.path.dirname(a["report"]), self.lanes(a)
        for name in ("report.md", "handback.md", "check-0123456789ab.ok", "check-0123456789ab.log", "notes.txt"):
            with open(da + "/" + name, "w") as f:
                f.write("a 的 %s\n" % name)
        self.reviewed(a)
        self.age(da + "/report.md", 5000)
        old = os.path.getmtime(da + "/report.md")
        with open(os.path.dirname(b["report"]) + "/review-x.md", "w") as f:
            f.write("擋合併 0\n")
        self.sh("git merge -q lane-a")
        review = "review-%s.md" % self.sh("git rev-parse lane-a").strip()[:12]
        out = self.sh('bash "$LANE" rm a b', 1)                                  # b is not merged: refused, not archived
        to, = self.archived(root)
        self.assertRegex(to, r"^a-\d{8}-\d{6}$")
        self.assertIn("removed a (reports in %s/archive/%s)" % (root, to), out)
        files = sorted(os.listdir(root + "/archive/" + to))
        self.assertEqual(files, ["check-0123456789ab.ok", "handback.md", "report.md", review])
        self.assertEqual(self.read(root + "/archive/" + to + "/report.md"), "a 的 report.md\n")
        self.assertAlmostEqual(os.path.getmtime(root + "/archive/" + to + "/report.md"), old, delta=1)   # the time is kept
        self.assertFalse(os.path.exists(da))
        self.assertTrue(os.path.isfile(os.path.dirname(b["report"]) + "/review-x.md"))
        self.sh('bash "$LANE" rm nosuch', 1)
        self.assertEqual(self.archived(root), [to])

    def test_rm_that_cannot_archive_or_remove_keeps_the_lane_and_leaves_no_archive(self):
        a, = self.new("main a")
        self.work(a)
        self.sh("git merge -q lane-a")
        da, root = os.path.dirname(a["report"]), self.lanes(a)
        with open(root + "/archive", "w") as f:                                  # a file where the folder goes
            f.write("x")
        self.assertIn("kept a: its reports could not be copied", self.sh('bash "$LANE" rm a', 1))
        os.remove(root + "/archive")
        with open(da + "/review-0123456789ab.md", "w") as f:
            f.write("擋合併 0\n")
        if os.geteuid() != 0:                                                     # root reads it anyway
            os.chmod(da + "/review-0123456789ab.md", 0)
            self.assertIn("kept a: its reports could not be copied", self.sh('bash "$LANE" rm a', 1))
            self.assertEqual(self.archived(root), [])                              # the half made folder is gone
            os.chmod(da + "/review-0123456789ab.md", 0o644)
        self.sh("git worktree lock '%s'" % a["worktree"])                         # git worktree remove fails
        self.assertIn("kept a: git worktree remove failed", self.sh('bash "$LANE" rm a', 1))
        self.assertEqual(self.archived(root), [])
        self.assertTrue(os.path.isdir(a["worktree"]) and os.path.isfile(da + "/report.md"))
        self.assertIn("lane-a", self.sh("git branch"))
        self.sh("git worktree unlock '%s'" % a["worktree"])
        os.mkdir(da + "/rm.lock")                                               # another rm is under way
        self.assertIn("kept a: another lane.sh rm removes it now", self.sh('bash "$LANE" rm a', 1))
        self.assertEqual(self.archived(root), [])
        self.assertTrue(os.path.isdir(a["worktree"]))
        os.rmdir(da + "/rm.lock")
        self.sh('bash "$LANE" rm a')
        self.assertEqual(len(self.archived(root)), 1)

    RESERVED = ("archive", "retro", "since", "conflict-stop", "plan-review-x")   # what lane.sh itself keeps in the lanes folder

    def test_new_refuses_the_names_lane_sh_uses_itself(self):
        for n in self.RESERVED:
            out = self.sh('bash "$LANE" new --no-plan t main ok %s' % n, 1)
            self.assertIn("name %s: lane.sh uses it in the lanes folder" % n, out)
            self.assertNotIn("lane-ok", self.sh("git branch"), n)                 # refused before anything is made
            self.assertEqual(len(self.sh("git worktree list").splitlines()), 1, n)
        for n in ("../b", "-b", "b.c"):                                          # refused by name, not by git later
            self.assertIn("name %s: letters, digits, - and _ only" % n, self.sh("bash \"$LANE\" new --no-plan t main ok '%s'" % n, 1))
            self.assertIn("no lane %s: name %s: letters" % (n, n), self.sh("bash \"$LANE\" rm '%s'" % n, 1))

    def test_rm_of_a_reserved_name_keeps_the_archive(self):
        a, = self.new("main a")
        self.work(a)
        self.sh("git merge -q lane-a")
        root = self.lanes(a)
        self.sh('bash "$LANE" rm a')
        to, = self.archived(root)
        # a lane named archive made before new refused the name: committed and merged, so rm would take it
        self.sh("git worktree add -q -b lane-archive '%s/archive/tree' main" % root)
        self.sh("git merge -q lane-archive")
        for n in self.RESERVED:
            self.assertIn("name %s: lane.sh uses it in the lanes folder" % n, self.sh('bash "$LANE" rm %s' % n, 1))
            self.assertIn("name %s: lane.sh uses it in the lanes folder" % n, self.sh('bash "$LANE" review %s' % n, 1))
        self.assertEqual(self.archived(root), sorted([to, "tree"]))
        self.assertTrue(os.path.isfile(root + "/archive/" + to + "/report.md"))

    def test_two_rms_at_once_keep_one_archive(self):
        lanes = self.new("main a b c d e f")            # a race shows only sometimes: six tries
        root = self.lanes(lanes[0])
        for lane in lanes:
            self.work(lane, lane["branch"])
        self.sh("git merge -q lane-a lane-b lane-c lane-d lane-e lane-f")
        for lane in lanes:
            n = lane["branch"][5:]
            runs = [subprocess.Popen('bash "$LANE" rm ' + n, shell=True, cwd=self.repo, text=True,
                                     env={**ENV, "LANE_ROOT": self.top + "/lanes", "LANE": LANE},
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT) for _ in range(2)]
            outs = [(r.wait(), r.stdout.read()) for r in runs]
            for r in runs:
                r.stdout.close()
            self.assertIn(0, [c for c, _ in outs], outs)
            self.assertEqual(len([x for x in self.archived(root) if x.startswith(n + "-")]), 1, outs)
            self.assertFalse(os.path.exists(os.path.dirname(lane["report"])), outs)

    def new_in(self, repo, args):
        out = self.sh('bash "$LANE" new --no-plan test ' + args, cwd=repo)
        return [dict(re.findall(r"^  (\w+): +(.+?)(?: \(.*)?$", b, re.M)) for b in re.split(r"(?m)^lane ", out)[1:]]

    def retro_section(self):
        out = self.sh('HOME="%s" bash "$LANE" retro' % self.top)
        text = self.read(self.lane_root() + "/retro/facts.md")
        return out, text[text.index("## 3."):text.index("## 4.")]

    def test_retro_lists_what_moved_since_the_last_retro_in_every_repository(self):
        a, b, c = self.new("main a b c")
        root = self.lanes(a)
        for lane in (a, b, c):
            n = lane["branch"][5:]
            with open(lane["report"], "w") as f:
                f.write("%s 的報告\n" % n)
            if n != "c":
                self.work(lane, n)
        self.sh("git merge -q lane-a lane-b")
        self.sh('bash "$LANE" rm a b')
        to_a, to_b = self.archived(root)
        self.age(root + "/archive/" + to_a, 7200)
        self.age(root + "/archive/" + to_b, 10)
        self.age(os.path.dirname(c["report"]), 7200)                          # no commit, old files
        others = {}
        for name, ago in (("busy", 0), ("quiet", 7200)):                       # other repositories, the same LANE_ROOT
            repo = self.top + "/" + name
            os.makedirs(repo)
            self.sh("git init -q -b main", cwd=repo)
            self.work({"worktree": repo}, "base")
            x, = self.new_in(repo, "main x")
            with open(x["report"], "w") as f:
                f.write("%s 的報告\n" % name)
            self.age(os.path.dirname(x["report"]), ago)
            others[name] = self.lanes(x)
            if ago:
                os.remove(others[name] + "/unreviewed.log")                    # a line of today would count as moving
        os.makedirs(root + "/retro", exist_ok=True)
        with open(root + "/retro/last", "w") as f:
            f.write("%d\n" % (time.time() - 3600))
        start = int(time.time())
        out, lanes = self.retro_section()
        self.assertIn("/retro/last; for an earlier time, edit it)", out)
        self.assertIn("### b（已刪除，歸檔於 archive/%s）" % to_b, lanes)
        self.assertIn("b 的報告", lanes)
        self.assertIn("lanes 資料夾：" + others["busy"], lanes)
        self.assertIn("busy 的報告", lanes)
        for gone in ("a 的報告", "c 的報告", "quiet 的報告", others["quiet"]):
            self.assertNotIn(gone, lanes)
        self.assertIn("另有 2 個 lane 在 --since 之前", lanes)
        self.assertIn("其他 1 個 lanes 資料夾", lanes)
        self.assertGreaterEqual(int(self.read(root + "/retro/last")), start)   # the next retro starts here
        self.assertLessEqual(int(self.read(root + "/retro/last")), time.time())
        self.age(others["busy"] + "/x", 10)                                    # moved before this retro began
        _, lanes = self.retro_section()
        self.assertNotIn("b 的報告", lanes)
        self.assertNotIn("busy 的報告", lanes)
        with open(root + "/retro/last", "w") as f:                               # unreadable: the first new is used
            f.write("yesterday\n")
        with open(root + "/since", "w") as f:
            f.write("%d\n" % (time.time() - 3600))
        out, lanes = self.retro_section()
        self.assertIn("retro/last holds no time, not used", out)
        self.assertIn("%s/since; for an earlier time" % root, out)
        self.assertIn("b 的報告", lanes)
        self.assertNotIn("a 的報告", lanes)
        for f in ("/retro/last", "/since"):
            os.remove(root + f)
        out, lanes = self.retro_section()
        self.assertIn("retro: since the start", out)
        for n in ("a", "b", "c", "busy", "quiet"):
            self.assertIn("%s 的報告" % n, lanes)

    def conflict(self, lane, path):
        self.work(lane, path)
        return self.sh('bash "$LANE" merge --no-review test %s' % lane["branch"][5:], 1)

    def test_the_same_file_in_conflict_twice_stops_new(self):
        a, b = self.new("main a b")
        self.sh("echo main > shared && git add -A && git commit -qm main")
        out = self.conflict(a, "shared")
        self.assertNotIn("第二次", out)
        out = self.sh('bash "$LANE" merge --no-review test a', 1)            # the same lane and commit again: not a second
        self.assertNotIn("第二次", out)
        out = self.conflict(b, "shared")
        self.assertIn("同一檔第二次衝突", out)
        self.assertIn("lane.sh decide", out)
        stop = self.lanes(a) + "/conflict-stop"
        self.assertTrue(os.path.isfile(stop))
        self.assertIn("conflict-stop", self.sh('bash "$LANE" status'))
        self.assertIn("第二次", self.sh('bash "$LANE" new --no-plan test main c', 1))
        self.assertNotIn("lane-c", self.sh("git branch"))
        self.assertIn("needs a reason", self.sh('bash "$LANE" new --no-plan test --shared-ok "" main c', 1))
        self.new('--shared-ok "split into two files" main c')
        self.assertFalse(os.path.exists(stop))
        with open(self.lanes(a) + "/unreviewed.log") as f:
            self.assertIn("split into two files", f.read())
        self.new("main d")                                                    # once: the next new is not asked

    def test_a_fix_that_conflicts_again_counts(self):
        a, = self.new("main a")
        self.sh("echo main > shared && git add -A && git commit -qm main")
        self.conflict(a, "shared")
        self.work(a, "other")                                                 # a new commit, the same conflict
        self.assertIn("第二次", self.sh('bash "$LANE" merge --no-review test a', 1))

    def test_different_files_in_conflict_once_each_do_not_stop(self):
        a, b = self.new("main a b")
        self.sh("echo main > f1 && echo main > f2 && git add -A && git commit -qm main")
        self.assertNotIn("第二次", self.conflict(a, "f1"))
        self.assertNotIn("第二次", self.conflict(b, "f2"))
        self.assertFalse(os.path.exists(self.lanes(a) + "/conflict-stop"))
        self.new("main c")


if __name__ == "__main__":
    unittest.main()
