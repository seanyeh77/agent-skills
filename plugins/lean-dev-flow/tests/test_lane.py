#!/usr/bin/env python3
"""python3 test_lane.py: lane.sh in a small repository; what must never happen is that work is deleted."""
import json, os, re, shutil, signal, socket, subprocess, tempfile, time, unittest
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
        a, b = self.new("main a b")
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
        a, = self.new("--plan ../plan.md main a")
        self.assertIn(self.top + "/plan.md", a["done"])

    def test_wrong_input_makes_nothing(self):
        self.new("main a")
        for args in ("main b a", "main b b", "main ../b", "nosuch b", "main", ""):
            self.sh('bash "$LANE" new --no-plan test ' + args, 1)
            self.assertNotIn("lane-b", self.sh("git branch"), args)


    def test_overlap_names_the_files_two_lanes_change(self):
        a, b, c = self.new("main a b c")
        self.assertNotIn("changed by two", self.sh('bash "$LANE" status'))
        self.work(a, "shared")
        self.work(b, "shared")
        self.work(b, "only-b")
        self.sh("echo y > g && git add g && git commit -qm main")     # main moving on changes nothing
        out = self.sh('bash "$LANE" status')
        self.assertRegex(out, r"(?m)^changed by two or more lanes:\n  shared: a b$")
        self.assertNotIn("only-b:", out)
        self.assertNotIn("g:", out)
        self.sh("echo z > only-b", cwd=c["worktree"])                  # uncommitted work counts too
        self.assertRegex(self.sh('bash "$LANE" status'), r"(?m)^  only-b: b c$")

    def test_report_file_lives_in_the_lane(self):
        a, = self.new("main a")
        self.assertTrue(os.path.isfile(a["report"]))
        self.assertEqual(os.path.getsize(a["report"]), 0)
        self.assertTrue(a["report"].startswith(self.top + "/lanes/"))
        self.assertFalse(a["report"].startswith(a["worktree"]))

    def test_no_more_lanes_of_a_plan_until_the_real_thing_ran(self):
        def plan(*lines):
            with open(self.top + "/plan.md", "w") as f:
                f.write("# Plan\n\n## 驗收題目\n\n1. q\n\n%s\n" % "\n".join(lines))
        plan("- 實跑：`app up` → healthy")
        old = self.sh("git rev-parse HEAD").strip()
        a, b = self.new("--plan ../plan.md main a b")
        c, = self.new("--plan ../plan.md main c")                 # nothing merged yet: more of the first wave may start
        self.work(a)
        self.work(b, "g")
        self.sh('bash "$LANE" merge --no-review t a')
        first = self.sh("git rev-parse HEAD").strip()
        self.sh('bash "$LANE" merge --no-review t b && bash "$LANE" rm a b')   # known also when the lanes are gone
        run, ok = "- 實跑：`app up` → healthy", "- 實跑過：%s `app up` → healthy" % first
        for line in ("", "- 實跑過：%s `app up` → healthy" % old, "- 實跑過：%s `app up`" % first, "- 實跑過：%s `app up` → " % first,
                     "- 實跑過：`app up` → healthy", "- 實跑過：deadbeef `app up` → ok", "- 還沒實跑過：%s `app up` → ok" % first,
                     "- 實跑過：%s `app up` → <what it printed>" % first, "```\n%s\n```" % ok,
                     "- 實跑過：%s → healthy" % first,                              # which command?
                     "- 實跑過：%s `app parse` → ok" % first,                       # not the one planned, and not said
                     "- 實跑過：%s `app parse`（改跑 `app up`） → ok" % first):
            plan(run, line)
            out = self.sh('bash "$LANE" new --plan ../plan.md main d', 1)
            self.assertIn("nobody ran what it says", out, line)
            self.assertIn("Not run yet: app up.", out, line)
            self.assertNotIn("lane-d", self.sh("git branch"), line)
        plan(ok)                                                   # nothing planned: nothing it could be the run of
        self.assertIn("no 實跑 line: add", self.sh('bash "$LANE" new --plan ../plan.md main d', 1))
        self.new("--no-plan fix main fix")                         # what repairs a failed run
        with open(self.top + "/other.md", "w") as f:
            f.write("## 驗收題目\n- q\n")
        self.new("--plan ../other.md main o")                      # another plan does not wait
        short = self.sh("git rev-parse --short HEAD").strip()
        for n, line in enumerate((ok, "- **實跑過**：`%s` `app up` -> healthy" % short,
                                  "- 實跑過：%s `app up`（改跑 `app parse`，no screen here） → ok" % first,
                                  "- 實跑過：%s `app up`（改跑 `app parse`，沒有畫面（容器沒起）） → ok" % first,
                                  "- 實跑過：%s `app up` (改跑 `f()`, no screen) → ok" % first,
                                  "``` is the marker ```\n%s" % ok)):
            plan(run.replace("- 實跑：", "-\t實跑　：") if n == 1 else run, "- 實跑過：%s `app up` → too early" % old, line)
            self.new("--plan ../plan.md main ok%d" % n)

    def test_merge_names_the_planned_runs_nobody_did_yet(self):
        def plan(*lines):
            with open(self.top + "/plan.md", "w") as f:
                f.write("# Plan\n\n## 驗收題目\n\n1. q\n\n%s\n" % "\n".join(lines))
        runs = ("- 實跑：`app export` → a file", "- Real run: `app show` -> the column")
        plan(*runs)
        a, b, c = self.new("--plan ../plan.md main a b c")
        for lane, name in ((a, "f"), (b, "g"), (c, "h")):
            self.work(lane, name)
        said = "not run on the merged result yet, once its task is merged (實跑 in plan.md): "
        out = self.sh('bash "$LANE" merge --no-review t a b')
        self.assertEqual([x[len(said):] for x in out.splitlines() if x.startswith(said)], ["app export", "app show"])   # once, not per lane
        plan(*runs, "- 實跑過：%s `app export` → a file" % self.sh("git rev-parse --short HEAD").strip())
        out = self.sh('bash "$LANE" merge --no-review t c')
        self.assertEqual([x[len(said):] for x in out.splitlines() if x.startswith(said)], ["app show"])
        d, = self.new("--no-plan w main d")
        self.work(d, "i")
        self.assertNotIn("not run on", self.sh('bash "$LANE" merge --no-review t d'))
        shutil.copy(self.top + "/plan.md", self.top + r"/a|b\1&.md")   # the list never stops a merge that is done
        e, = self.new(r"--plan '../a|b\1&.md' main e")
        self.work(e, "j")
        self.assertIn(r"(實跑 in a|b\1&.md): app show", self.sh('bash "$LANE" merge --no-review t e'))
        with open(self.top + "/none.md", "w") as f:
            f.write("## 驗收題目\n- q\n\n- 實跑過：%s `x` → ok\n" % self.sh("git rev-parse HEAD").strip())
        g, = self.new("--plan ../none.md main g")
        self.work(g, "k")
        self.assertNotIn("not run on", self.sh('bash "$LANE" merge --no-review t g'))   # no empty line for a plan without one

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
        self.sh("mkdir -p docs/decisions && printf '已決定：A\\naffects: x\\n' > docs/decisions/pick-one.md")
        out = self.sh('bash "$LANE" new --no-plan test main a', 1)
        self.assertIn("pick-one.md", out)
        self.assertNotIn("lane-a", self.sh("git branch"))
        self.sh("git add -A && git commit -qm d")
        a, = self.new("main a")
        self.assertTrue(a["decisions"].endswith("/docs/decisions/pick-one.md "), a["decisions"])

    def two(self, check, **more):
        """Lanes a (file f) and b (file g), reviewed; the check can write in $OUT, which stays."""
        os.makedirs(self.top + "/out", exist_ok=True)
        self.dev({"check": "OUT='%s/out'; %s" % (self.top, check), **more})
        a, b = self.new("main a b")
        self.work(a)
        self.work(b, "g")
        self.reviewed(a)
        self.reviewed(b, name="lane-b")
        return a, b

    def out(self, name):
        return self.read("%s/out/%s" % (self.top, name))

    def nothing_left(self, *lanes):
        """No worktree, lock or process of a merge; the lanes are where they were."""
        self.assertFalse(os.path.exists(self.lanes(lanes[0]) + "/merge.lock"))
        self.assertNotIn("merge.lock", self.sh("git worktree list --porcelain"))
        self.assertEqual(self.sh("git status --porcelain --untracked-files=no"), "")
        for lane in lanes:
            self.assertEqual(self.sh("git status --porcelain --branch", cwd=lane["worktree"]).strip(), "## " + lane["branch"])

    def test_a_failed_check_merges_nothing(self):
        a, b = self.two("pwd > $OUT/where; ls > $OUT/files; echo run >> $OUT/count; echo check-output; test ! -e $OUT/fail")
        open(self.top + "/out/fail", "w").close()
        before = self.head()
        out = self.sh('bash "$LANE" merge a b', 1)
        self.assertIn("the check fails once lane a is merged", out)   # with a alone too: found by itself
        self.assertIn("nothing merged", out)
        self.assertIn("check-output", out)                     # the end of the output
        self.assertEqual(self.head(), before)
        self.assertRegex(self.read(self.lanes(a) + "/merges.log"), r"^\S+Z failed \d+s a b\n$")
        self.nothing_left(a, b)
        self.assertNotIn(self.out("where").strip(), (self.repo, a["worktree"], b["worktree"]))
        os.remove(self.top + "/out/fail")
        self.sh('bash "$LANE" merge a b')
        self.assertEqual(self.out("count").count("run"), 3)                  # both, then a alone; once for both when it passes
        self.assertTrue({"f", "g"} <= set(self.out("files").split()))        # on both together
        self.assertIn("lane-b", self.sh("git branch --merged main"))
        self.assertEqual(self.sh("git log --first-parent --format=%s -2").split("\n")[:2], ["Merge lane-b", "Merge lane-a"])
        log = self.read(self.lanes(a) + "/merges.log").splitlines()[1:]
        self.assertEqual([re.sub(r"^\S+Z \w{40}", "", l) for l in log],
                         [" %s %s %ss" % (n, self.sh("git rev-parse lane-" + n)[:12], log[0].split()[-1][:-1]) for n in "ab"])
        self.nothing_left(a, b)
        self.assertNotIn("merged by hand", self.sh('bash "$LANE" status'))
        self.sh('bash "$LANE" rm a b')

    def test_the_check_sees_the_merged_result_not_the_lane(self):
        self.two("test ! -e f || test ! -e g")                     # each alone passes, together they break
        self.sh('bash "$LANE" merge a')
        before = self.head()
        self.assertIn("the check fails once lane b is merged", self.sh('bash "$LANE" merge b', 1))   # b is behind main
        self.assertEqual(self.head(), before)

    def test_one_lane_does_not_pass_on_what_another_installed(self):
        # a needs what only b installs; both together fail for another reason, then a alone must fail too
        self.two("test -e installed-g && test ! -e g", lane_setup="for x in *; do touch installed-$x; done")
        out = self.sh('bash "$LANE" merge a b', 1)             # a is tried alone in a new worktree: what b installed is not there
        self.assertIn("the check fails once lane a is merged", out)
        self.assertNotIn("lane-a", self.sh("git branch --merged main"))
        self.assertIn("nothing merged", self.sh('bash "$LANE" merge a', 1))
        self.assertNotIn("lane-a", self.sh("git branch --merged main"))

    def test_a_failed_check_merges_the_lanes_before_the_one_it_fails_with(self):
        a, b = self.two("echo run >> $OUT/count; git rev-parse HEAD >> $OUT/seen; test ! -e g || test ! -e $OUT/fail",
                        lane_setup="echo set-up >> '%s/setups'" % self.top)
        c, d = self.new("main c d")
        os.remove(self.top + "/setups")
        for lane in (c, d):
            self.work(lane, lane["branch"])
            self.reviewed(lane, name=lane["branch"])
        open(self.top + "/out/fail", "w").close()
        out = self.sh('bash "$LANE" merge a c b d', 1)          # b is the third
        self.assertIn("the check fails once lane b is merged", out)
        self.assertIn("  merged before it: a c\n  not tried after it: d\n", out)
        self.assertNotIn("nothing merged", out)
        self.assertEqual(self.out("count").count("run"), 3)     # all four, the first two, the first three
        self.assertEqual(self.read(self.top + "/setups").count("set-up"), 3)   # set up again each time, in a worktree with nothing left in it
        kept = re.search(r"all of its output: (\S+/check-\w{12}\.log)\)", out).group(1)
        self.assertIn(self.head(), self.out("seen").split()[1])              # main is at the commit that passed
        self.assertEqual(self.sh("git log --first-parent --format=%s -2").split("\n")[:2], ["Merge lane-c", "Merge lane-a"])
        self.assertEqual(set(self.sh("git branch --merged main").split()) - set("+*"), {"lane-a", "lane-c", "main"})
        log = self.read(self.lanes(a) + "/merges.log").splitlines()
        self.assertRegex(log[0], r" a \w{12} \d+s$")
        self.assertRegex(log[2], r"Z failed \d+s b d$")
        self.assertIn("next: lane.sh rm a c\n", out)
        self.nothing_left(a, b, c, d)
        os.remove(self.top + "/out/fail")
        self.sh('bash "$LANE" merge b d')
        self.sh('bash "$LANE" rm a b c d')
        self.assertTrue(os.path.isfile(kept))                    # the output of the failure outlives the lanes

    def flaky(self, fails):
        """Lanes a and b, a check that fails the first FAILS times it sees both together."""
        a, b = self.two("echo run >> $OUT/count; test ! -e g || { echo x >> $OUT/both; test $(wc -l < $OUT/both) -gt %d; }" % fails)
        return a, b, self.sh('bash "$LANE" merge a b', 0 if fails < 2 else 1)

    def test_a_check_that_fails_once_and_then_passes_merges_all_and_says_so(self):
        a, b, out = self.flaky(1)
        self.assertEqual(self.out("count").count("run"), 3)      # both, a alone, both again
        self.assertIn("failed the first time and passed when run again", out)
        once = re.search(r"The output of the failure: (\S+-once\.log)", out).group(1)
        self.assertTrue(os.path.isfile(once))
        log = self.read(self.lanes(a) + "/merges.log").splitlines()
        self.assertRegex(log[0], r"Z flaky %s a b$" % re.escape(once))
        self.assertEqual(len(log), 3)                            # and a line for each lane, none that says failed
        self.assertIn("lane-b", self.sh("git branch --merged main"))
        self.nothing_left(a, b)

    def test_the_last_lane_is_named_only_when_all_fail_twice(self):
        a, b, out = self.flaky(2)
        self.assertEqual(self.out("count").count("run"), 3)
        self.assertIn("the check fails once lane b is merged", out)
        self.assertIn("  merged before it: a\n", out)
        self.assertNotIn("passed when run again", out)
        self.assertNotIn("flaky", self.read(self.lanes(a) + "/merges.log"))
        self.assertNotIn("lane-b", self.sh("git branch --merged main"))
        self.nothing_left(a, b)

    def ran(self, lane):
        with open(lane["report"].split(" (")[0], "w") as f:
            f.write("done\n- **實跑**：`app up` → healthy\n")

    def test_a_lane_of_high_risk_needs_mistakes_planted_by_the_reviewer(self):
        a, b = self.new("main a b")
        self.work(a)
        self.work(b, "g")
        for text in ("", "實跑：\n", "還沒實跑：x\n", "實跑：\r\n", "- **實跑：**\n"):              # nobody plants mistakes in what never ran
            with open(a["report"].split(" (")[0], "w") as f:
                f.write(text)
            self.assertIn("has no line 實跑", self.sh('bash "$LANE" review --high a', 1), text)
            self.assertFalse(os.path.exists(os.path.dirname(a["worktree"]) + "/high"))
        self.ran(a)
        out = self.sh('bash "$LANE" review --high a')
        self.assertRegex(out, r"(?m)^  verify: +high risk: plant 3 or more mistakes of your own")
        head = self.sh("git rev-parse lane-a")[:12]
        self.assertIn("mutate.py LIST.json --at %s, run in the worktree" % head, out)
        self.dev({"lane_setup": "pnpm install --offline"})
        self.assertIn("--at %s --setup pnpm\\ install\\ --offline, run" % head, self.sh('bash "$LANE" review a'))
        os.remove(self.repo + "/dev.json")
        self.assertNotIn("verify:", self.sh('bash "$LANE" review b'))
        self.reviewed(b, name="lane-b")
        review = self.reviewed(a)
        for line in ("", "放錯 0/0", "放錯 2", "抓到 3/3", "放錯 2/2", "放錯 0/3", "放錯 2/3", "放錯 4/3", "放錯 3/3 個"):   # 2/3: one not caught, and no item says so
            with open(review, "w") as f:
                f.write("擋合併 0\n應修 0\n小問題 0\n%s\n" % line)
            self.assertIn("lane a is high risk", self.sh('bash "$LANE" merge a b', 1), line)
            self.assertNotIn("lane-b", self.sh("git branch --merged main"))
        self.sh('bash "$LANE" merge b')
        said = "--no-review only lets a commit through that comes after a reviewed one"
        os.rename(review, review + ".away")                     # no review of this commit, none of an earlier one
        self.assertIn(said, self.sh('bash "$LANE" merge --no-review "read it" a', 1))
        os.rename(review + ".away", review)
        self.work(a, "comment")                                 # a commit after the reviewed one
        for text in ("擋合併 1\n應修 0\n小問題 0\n放錯 3/3\n", "擋合併 0\n應修 0\n小問題 0\n放錯 2/3\n"):
            with open(review, "w") as f:
                f.write(text)
            self.assertIn(said, self.sh('bash "$LANE" merge --no-review "a comment" a', 1), text)
        with open(review, "w") as f:
            f.write("擋合併 0\n應修 0\n小問題 0\n放錯：03/3\n")
        self.assertIn("has no review", self.sh('bash "$LANE" merge a', 1))
        self.assertNotIn("lane-a", self.sh("git branch --merged main"))
        self.sh('bash "$LANE" merge --no-review "a comment" a')
        c, = self.new("main c")                                 # the review of the head itself: K = N lets it in
        self.work(c, "h")
        self.ran(c)
        self.sh('bash "$LANE" review --high c')
        self.reviewed(c, name="lane-c")
        self.assertIn("lane c is high risk", self.sh('bash "$LANE" merge c', 1))
        with open(self.reviewed(c, name="lane-c"), "w") as f:
            f.write("擋合併 1\n應修 0\n小問題 0\n放錯 3/4\n")
        self.assertIn("擋合併 1", self.sh('bash "$LANE" merge c', 1))      # one that does great harm
        with open(self.reviewed(c, name="lane-c"), "w") as f:
            f.write("擋合併 0\n應修 1\n小問題 0\n放錯 2/4\n")
        self.assertIn("lane c is high risk", self.sh('bash "$LANE" merge c', 1))   # two not caught, one item
        with open(self.reviewed(c, name="lane-c"), "w") as f:
            f.write("擋合併 0\n應修 1\n小問題 1\n放錯 2/4\n")                    # small ones, each an item
        self.sh('bash "$LANE" merge c')

    def test_a_failed_setup_stops_the_merge_and_setup_can_copy_from_this_checkout(self):
        self.dev({"lane_setup": "test ! -e '%s/bad' && cp -r \"$LANE_MAIN/node_modules\" ." % self.top, "check": "test -f node_modules/x/i.js"})
        a, = self.new("main a")
        self.assertTrue(os.path.isfile(a["worktree"] + "/node_modules/x/i.js"))
        self.work(a)
        self.reviewed(a)
        open(self.top + "/bad", "w").close()
        self.assertIn("nothing merged", self.sh('bash "$LANE" merge a', 1))
        self.nothing_left(a)
        os.remove(self.top + "/bad")
        self.sh('bash "$LANE" merge a')

    def test_what_changes_while_the_check_runs_stops_the_merge(self):
        for do, said in (("echo fixed > g", "changed the files"), ("git commit -q --allow-empty -m late", "changed the files or the commit"),
                         ("git -C '%s' switch -q -c other%%d" % self.repo, "another branch was checked out"),
                         ("git -C $B commit -q --allow-empty -m late", "lane b: a commit came in")):
            with self.subTest(do):
                a, b = self.two("true")
                self.dev({"check": "B='%s'; %s" % (b["worktree"], do.replace("%d", "1"))})
                before = self.head()
                out = self.sh('bash "$LANE" merge a b', 1)
                self.assertIn(said, out)
                self.assertIn("nothing merged", out)
                self.assertEqual(self.sh("git rev-parse main").strip(), before)
                self.assertEqual(self.head(), before)
                self.sh("git switch -q main")
                self.nothing_left(a, b)
                for n, lane in (("a", a), ("b", b)):
                    self.sh("git worktree remove --force '%s' && git branch -qD lane-%s && rm -r '%s/%s'" % (lane["worktree"], n, self.lanes(a), n))

    def test_a_merge_that_is_stopped_stops_its_check(self):
        a, b = self.two("echo $$ > $OUT/pid; sleep 30; echo end > $OUT/end")
        for sig in (signal.SIGTERM, signal.SIGINT):
            r = subprocess.Popen(["bash", LANE, "merge", "a"], cwd=self.repo, env={**ENV, "LANE_ROOT": self.top + "/lanes"},
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            until = time.monotonic() + 20
            while not (os.path.exists(self.top + "/out/pid") and self.out("pid").strip()):
                self.assertLess(time.monotonic(), until)
                time.sleep(0.05)
            r.send_signal(sig)
            self.assertNotEqual(r.wait(15), 0)
            self.assertRaises(ProcessLookupError, os.kill, int(self.out("pid")), 0)
            self.nothing_left(a, b)
            os.remove(self.top + "/out/pid")
        self.assertNotIn("lane-a", self.sh("git branch --merged main"))

    def test_a_check_that_does_not_end_by_itself_is_killed(self):
        self.two("trap '' TERM; echo $$ > $OUT/pid; for i in $(seq 300); do sleep 0.2; done")
        r = subprocess.Popen(["bash", LANE, "merge", "a"], cwd=self.repo, env={**ENV, "LANE_ROOT": self.top + "/lanes"},
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        until = time.monotonic() + 20
        while not (os.path.exists(self.top + "/out/pid") and self.out("pid").strip()):
            self.assertLess(time.monotonic(), until)
            time.sleep(0.05)
        r.send_signal(signal.SIGTERM)
        self.assertNotEqual(r.wait(30), 0)
        self.assertRaises(ProcessLookupError, os.kill, int(self.out("pid")), 0)
        self.assertFalse(os.path.exists(self.top + "/lanes/merge.lock"))

    def test_a_folder_the_check_made_read_only_does_not_keep_the_lock(self):
        a, b = self.two("mkdir ro; touch ro/x $OUT/store; ln $OUT/store ro/linked 2>/dev/null; chmod 400 $OUT/store; chmod 555 ro")
        self.sh('bash "$LANE" merge a')
        self.nothing_left(a, b)
        self.assertEqual(os.stat(self.top + "/out/store").st_mode & 0o777, 0o400)   # a hard link: its file keeps its mode
        self.assertEqual([n for n in os.listdir(self.lanes(a)) if n.startswith("left-")], [])   # removed, not only moved away
        self.sh('bash "$LANE" merge b')

    def test_a_merge_after_a_killed_one_needs_only_the_lock_removed(self):
        a, b = self.two("true")
        lock = self.lanes(a) + "/merge.lock"
        self.sh("mkdir '%s' && git worktree add -q --detach '%s/work' && rm -r '%s'" % (lock, lock, lock))
        self.sh('bash "$LANE" merge a')
        self.nothing_left(a, b)

    def test_no_review_does_not_let_a_blocking_review_through(self):
        a, b = self.two("true")
        self.reviewed(b, (2, 0, 0), name="lane-b")
        self.assertIn("擋合併 2", self.sh('bash "$LANE" merge --no-review "read the fix" a b', 1))
        self.reviewed(b, name="lane-b")
        self.work(a, "fix")
        out = self.sh('bash "$LANE" merge --no-review "read the fix" a b')
        self.assertIn("lane a: not reviewed (read the fix)", out)
        self.assertEqual(len(self.read(self.lanes(a) + "/unreviewed.log").split("without review")), 2)   # a, not b

    def test_the_same_lane_twice_is_refused(self):
        a, b = self.two("true")
        self.assertIn("twice", self.sh('bash "$LANE" merge a a', 1))

    def test_a_conflict_between_two_lanes_merges_neither(self):
        a, b = self.new("main a b")
        self.work(a, "shared")
        self.sh("echo y > shared && git add -A && git commit -qm work", cwd=b["worktree"])
        before = self.head()
        out = self.sh('bash "$LANE" merge --no-review test a b', 1)
        self.assertIn("lane b conflicts with main and a", out)
        self.assertIn("First: lane.sh merge a", out)
        self.assertEqual(self.head(), before)
        for lane in (a, b):
            self.assertEqual(self.sh("git status --porcelain --branch", cwd=lane["worktree"]).strip(), "## " + lane["branch"])
        self.sh('bash "$LANE" merge --no-review test b a', 1)
        self.sh('bash "$LANE" merge --no-review test a')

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
        self.sh("mkdir -p docs/decisions && printf '已決定：選A\\naffects: x\\n' > docs/decisions/中文-標題.md")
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
        self.dev({"check": "true"})
        a, = self.new("main a")
        self.work(a)
        self.reviewed(a)
        self.assertNotIn("PWNED", self.sh('bash "$LANE" merge a'))
        self.assertFalse(os.path.exists(self.top + "/pwned"))

    def test_the_check_runs_on_the_head_that_is_merged(self):
        a, b = self.two("ls > $OUT/files")
        self.sh("git checkout -q --detach HEAD~1", cwd=a["worktree"])       # wherever the lane's own worktree is
        self.sh('bash "$LANE" merge a')
        self.assertIn("f", self.out("files").split())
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

    # lane_setup and lane_probe, a plan review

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
        r = subprocess.run('bash "$LANE" new --no-plan t main a b c', shell=True, cwd=self.repo,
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
        for data in ({"lane_setup": 1}, {"lane_probe": ""}, "{not json", "[1]"):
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
        return "派工訊息裡沒有" in r.stdout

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

    # lane.sh rm keeps the reports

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
        for name in ("report.md", "handback.md", "check-0123456789ab.log", "notes.txt"):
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
        self.assertEqual(files, ["base", "handback.md", "report.md", review])    # base: its time is when the lane was made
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

    RESERVED = ("archive", "retro", "since", "plan-review-x")   # what lane.sh itself keeps in the lanes folder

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


if __name__ == "__main__":
    unittest.main()
