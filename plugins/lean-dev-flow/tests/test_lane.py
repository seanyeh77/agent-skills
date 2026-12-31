#!/usr/bin/env python3
# reads: skills/lean-dev-flow/scripts/lane.sh skills/lean-dev-flow/scripts/plan_slice.py skills/lean-dev-flow/scripts/bg.sh skills/lean-dev-flow/references/acceptance.md skills/lean-dev-flow/references/faster-checks.md skills/lean-dev-flow/templates/scripts/mutate.py hooks/dispatch_guard.py hooks/hook_log.py
"""python3 test_lane.py: lane.sh in a small repository; what must never happen is that work is deleted."""
import fcntl, glob, json, os, re, shlex, shutil, signal, socket, subprocess, tempfile, time, unittest
os.environ["LEAN_DEV_FLOW_LOG"] = "off"   # the hooks run by these tests do not count as real use

LANE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills", "lean-dev-flow", "scripts", "lane.sh")
ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com", "LANE_TICK": "0.05"}   # a round of waiting: 1 second without it
ENV.pop("CODEX_THREAD_ID", None)   # these tests may run in Codex


class Lane(unittest.TestCase):
    def setUp(self):
        self.top = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.top, True)
        self.addCleanup(self.quiet, True)   # before the folder goes: a check outlives the command that started it
        self.repo = self.top + "/my app"
        os.mkdir(self.top + "/bin")
        self.docker("exit 1\n")   # status asks docker: never the one of this computer
        self.tool("ps", '[ "$*" = "-A -o pid=,ppid=,etime=,comm=" ] || PATH=${PATH#*:} exec ps "$@"\n')   # status looks at every program of this computer
        self.env = {"LANE_ROOT": self.top + "/lanes", "PATH": self.top + "/bin:" + os.environ["PATH"]}
        os.makedirs(self.repo + "/node_modules/x")
        self.sh("echo 1 > node_modules/x/i.js; echo node_modules/ > .gitignore; git init -q -b main && git add -A && git commit -qm base")

    def sh(self, cmd, want=0, cwd=None):
        r = subprocess.run(cmd, shell=True, cwd=cwd or self.repo, env={**ENV, **self.env, "LANE": LANE},
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, want, cmd + "\n" + r.stdout + r.stderr)
        return r.stdout + r.stderr

    def start(self, args, cwd=None, **env):
        """lane.sh ARGS beside the test; said() is what it printed so far"""
        path = "%s/said-%d" % (self.top, len(glob.glob(self.top + "/said-*")))
        with open(path, "w") as f:
            p = subprocess.Popen(["bash", LANE] + args.split(), cwd=cwd or self.repo, env={**ENV, **self.env, **env},
                                 stdout=f, stderr=subprocess.STDOUT, start_new_session=True,
                                 preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL))   # ignored when these tests run in the background
        self.addCleanup(lambda: p.poll() is not None or (p.kill(), p.wait()))
        p.said = lambda: self.read(path)
        return p

    def until(self, true, what, seconds=30):
        end = time.monotonic() + seconds
        while not true():
            self.assertLess(time.monotonic(), end, what)
            time.sleep(0.02)

    def ends(self, p, want=0):
        """waits for a start(): what it printed"""
        try:
            self.assertEqual(p.wait(60), want, p.said())
        except subprocess.TimeoutExpired:
            self.fail("still runs: " + p.said())
        return p.said()

    def quiet(self, stop=False):
        """waits until no check runs: each holds a lock on its log, and one on check.turn. stop: ends them first"""
        logs = glob.glob(self.top + "/lanes/*/*/check-*.log")
        for path in logs + glob.glob(self.top + "/lanes/*/check.turn"):
            with open(path) as f:
                def free():
                    try:
                        return fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB) or True
                    except BlockingIOError:
                        return False
                if stop and path in logs and not free():
                    os.killpg(int(self.read(path[:-4] + ".pid")), signal.SIGTERM)
                self.until(free, "a check still runs: " + path, 60)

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
        out = self.sh('bash "$LANE" merge --no-check t a')
        self.assertIn("lane-a", self.sh("git branch --merged main"))
        self.assertIn("next: lane.sh rm a\n", out)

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
        self.sh('bash "$LANE" merge --no-check t a')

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
        out = self.sh('bash "$LANE" merge --no-review "README wording" --no-check t a')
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
        self.sh('bash "$LANE" merge --no-check t a')

    def test_status_says_what_to_do_next(self):
        a, b, c = self.new("main a b c")
        self.work(a)
        self.reviewed(a)
        self.sh('bash "$LANE" merge --no-check t a')
        self.work(b, "g")
        out = self.sh('bash "$LANE" status')
        self.assertRegex(out, r"(?m)^a .*lane\.sh rm a")
        self.assertRegex(out, r"(?m)^b .*lane\.sh review b")
        self.assertRegex(out, r"(?m)^c .*no commit")
        lanes = os.path.dirname(os.path.dirname(a["report"]))
        self.assertTrue(os.path.isfile(lanes + "/status.md"))
        self.sh('bash "$LANE" rm a')
        self.assertNotRegex(self.sh('bash "$LANE" status'), r"(?m)^a ")

    def tool(self, name, does):
        """a program for this test only: DOES is its shell script"""
        with open("%s/bin/%s" % (self.top, name), "w") as f:
            f.write("#!/bin/sh\n" + does)
        os.chmod(f.name, 0o755)

    def docker(self, does):
        self.tool("docker", does)

    def piled(self):
        return (self.sh('bash "$LANE" status').split("piled up:\n") + [""])[1].split("saved to ")[0]

    def commit(self, branch, start=""):
        self.sh("git checkout -q -b '%s' %s && git commit -q --allow-empty -m '%s'" % (branch, start, branch))

    def test_status_names_merged_branches(self):
        self.sh("git branch started")                                               # somebody may just have begun
        self.commit("done;x")
        self.commit("open")
        self.sh("git checkout -q main && git merge -q 'done;x' && git tag main open")   # a tag of the same name is not the branch
        self.assertEqual(self.piled().splitlines(), ["  branches merged into main: git branch -d -- done\\;x"])
        self.sh("git tag -d main && git branch -d -- 'done;x' && git worktree add -q -b side ../side && git -C ../side commit -q --allow-empty -m s && git merge -q side")
        self.assertEqual(self.piled(), "")                                          # in use
        for stays in ("develop", "release/1", "pushed", "gone"):
            self.commit(stays, "main")
        self.sh("git checkout -q main && git merge -q -m m develop release/1 pushed gone && git remote add origin . && git update-ref refs/remotes/origin/pushed pushed"
                " && for b in pushed gone; do git config branch.$b.remote origin && git config branch.$b.merge refs/heads/$b; done")
        self.assertEqual(self.piled().splitlines(), ["  branches merged into main: git branch -d -- gone"])

    def test_status_asks_the_main_branch_not_this_checkout(self):
        self.commit("topic")
        self.sh("git checkout -q --detach")
        self.assertEqual(self.piled(), "")                                          # in main it is not: deleted, its commits are gone
        self.commit("team/trunk", "main")
        self.commit("next")
        self.assertEqual(self.piled(), "")
        self.sh("git checkout -q team/trunk && git merge -q next && git symbolic-ref refs/remotes/origin/HEAD refs/remotes/origin/team/trunk && git checkout -q main")
        self.assertEqual(self.piled().splitlines(), ["  branches merged into team/trunk: git branch -d -- next"])
        self.sh("git symbolic-ref -d refs/remotes/origin/HEAD && git checkout -q topic && git branch -m main other")
        self.assertEqual(self.piled(), "")                                          # which one is the main branch? not known

    def test_status_names_worktrees_and_a_long_claude_md(self):
        self.sh("git worktree add -q --detach '../si de' && git worktree add -q --detach ../b && mv '../si de' ../moved && rm -r ../b && seq 100 > CLAUDE.md")
        out = self.piled()
        self.assertIn("  worktrees whose folder is gone: %s/b, %s/si de. Moved: git worktree repair NEW-PLACE. Deleted: git worktree prune" % (self.top, self.top), out)
        self.assertNotIn("CLAUDE.md has", out)
        self.sh("git worktree repair ../moved && git worktree prune && seq 101 > CLAUDE.md")
        self.assertEqual(self.piled().splitlines(), ["  CLAUDE.md has 101 lines, every conversation reads them all: move details to docs/ until it has 100"])

    @unittest.skipUnless(os.path.isdir("/proc/self"), "needs /proc")
    def test_status_names_programs_left_running(self):
        a, = self.new("main a")
        def orphan(folder):
            pid = int(self.sh("cd '%s' && { setsid sleep 300 > /dev/null 2>&1 & echo $!; }" % folder))
            self.addCleanup(os.kill, pid, signal.SIGKILL)
            return pid
        os.remove(self.top + "/bin/ps")
        old, young, child, tmux, elsewhere = [orphan(a["temp"]) for _ in range(4)] + [orphan(self.repo)]
        self.assertEqual(self.piled(), "")                                          # the real ps: all of them are young
        with open(self.top + "/bin/ps", "w") as f:                                  # nobody waits an hour here
            f.write("#!/bin/sh\n[ \"$1\" = -A ] || PATH=${PATH#*:} exec ps \"$@\"\nprintf '%%7d %%7d %%11s %%s\\n' %d 1 01:00:00 sleep %d 1 59:59 sleep %d %d 2-01:00:00 sleep %d 1 01:00:00 tmux: %d 1 01:00:00 sleep %d 1 01:00:00 sh\n"
                    % (old, young, child, os.getpid(), tmux, elsewhere, os.getpid()))
        os.chmod(self.top + "/bin/ps", 0o755)
        shutil.rmtree(a["temp"])                                                    # as after a test: the folder is gone, the program is not
        out = self.piled().splitlines()
        self.assertEqual(len(out), 1, out)
        self.assertRegex(out[0], r"^  runs since 01:00:00 and what started it is gone: sleep, process %d, in a/tmp" % old)

    def test_status_names_build_cache_and_images(self):
        def docker(cache, *images):
            self.docker("case $1 in system) printf 'Images 9GB (1%%%%)\\nBuild Cache %s\\n';; images) [ \"$2\" = app ] && printf '%s';; esac\n"
                        % (cache, "".join("%s app:%s\\n" % tuple(i.split()) for i in images)))
        docker("1.999GB")
        self.assertEqual(self.piled(), "")
        for size in ("2GB", "1.1TB"):
            docker(size)
            self.assertIn("  build cache that nothing uses, %s " % size, self.piled())
        docker("900MB", "9 <none>", "3 latest", "3 v3", "2 v2", "1 v1")
        self.assertEqual(self.piled(), "")                                          # dev.json names no image
        self.dev({"image": "app"})
        self.assertEqual(self.piled().splitlines(), ["  more than two images, last built first: app:latest = app:v3, app:v2, app:v1. "
                         "Keep the one that runs (docker ps) and the one to go back to, docker rmi the rest"])
        docker("0B", "9 <none>", "3 latest", "3 v3", "2 v2")                       # three names, two images
        self.assertEqual(self.piled(), "")
        self.docker("exit 1\n")                                                     # no service: nothing to say
        self.assertEqual(self.piled(), "")
        self.docker("[ $1 = system ] || exec sleep 60\necho 'Build Cache 3GB'\n")
        start = time.monotonic()
        out = self.piled()
        self.assertLess(time.monotonic() - start, 30)
        self.assertIn("  build cache that nothing uses, 3GB ", out)
        self.assertIn("  docker did not answer within 5 seconds", out)
        self.docker("")
        self.dev({"image": 3})
        self.assertIn("(the rest could not be looked at)", self.piled())            # and status goes on

    def test_new_marks_the_repository(self):
        a, = self.new("main a")
        with open(os.path.join(self.repo, ".git", "lean-dev-flow-lanes")) as f:
            self.assertEqual(f.read().strip(), os.path.dirname(os.path.dirname(a["report"])))

    # dev.json, decisions, the check before a merge, merges by hand, the same file in conflict twice

    def dev(self, data):
        """dev.json, in a commit: merge and the check read it from the merged files"""
        with open(self.repo + "/dev.json", "w") as f:
            f.write(data if isinstance(data, str) else json.dumps(data))
        self.sh("git add dev.json && git commit -q --allow-empty -m dev.json")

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
        """No folder, worktree or process of a merge or a check; the lanes are where they were."""
        self.quiet()
        self.assertEqual([n for n in os.listdir(self.lanes(lanes[0])) if re.match(r"(merge|check)\.\d", n)], [])
        self.assertNotRegex(self.sh("git worktree list --porcelain"), r"(?m)^worktree .*/(merge|check)\.\d+/work$")   # these tests run in such a folder themselves, when lane.sh checks this repository
        self.assertEqual(self.sh("git status --porcelain --untracked-files=no"), "")
        for lane in lanes:
            self.assertEqual(self.sh("git status --porcelain --branch", cwd=lane["worktree"]).strip(), "## " + lane["branch"])

    # a check that waits for go(), at most 30 seconds, so that a test can do something while it runs
    GATE = "echo start >> $OUT/runs; for i in $(seq 1500); do [ ! -e $OUT/go ] || break; sleep 0.02; done; echo end >> $OUT/runs"

    def go(self):
        open(self.top + "/out/go", "w").close()

    def runs(self):
        """what the checks wrote in $OUT/runs"""
        return self.out("runs").split() if os.path.exists(self.top + "/out/runs") else []

    def logs(self, lane):
        return sorted(glob.glob(os.path.dirname(lane["report"]) + "/check-*.log"), key=os.path.getmtime)

    def last(self, lane):
        """the last line of the newest check of the lane: how it went"""
        return (self.read(self.logs(lane)[-1]).splitlines() or [""])[-1]

    def fix(self, lane, name="lane-a", file="fix"):
        """a review with something to change, and the change: the next review is one of a fix"""
        self.reviewed(lane, (1, 0, 0), name)
        self.work(lane, file)

    def below(self, pid):
        """pid and every process it started, itself first"""
        kids, out = {}, [pid]
        for line in subprocess.run(["ps", "-eo", "pid=,ppid="], capture_output=True, text=True).stdout.splitlines():
            kids.setdefault(int(line.split()[1]), []).append(int(line.split()[0]))
        for p in out:
            out += kids.get(p, [])
        return out

    def gone(self, pid):
        try:
            return os.kill(int(pid), 0) or False
        except ProcessLookupError:
            return True

    def test_a_lane_of_high_risk_needs_mistakes_planted_by_the_reviewer(self):
        a, b = self.new("main a b")
        self.work(a)
        self.work(b, "g")
        out = self.sh('bash "$LANE" review --high a')
        self.assertRegex(out, r"(?m)^  verify: +high risk: plant 3 or more mistakes of your own")
        self.assertIn("each one the tests did not catch is an item 應修 (a test is missing)", out)
        head = self.sh("git rev-parse lane-a")[:12]
        self.assertIn("mutate.py LIST.json --at %s, run in the worktree" % head, out)
        start, wait = re.search(r"\((BG_DIR=.*?), run in the worktree", out)[1], re.search(r"then (BG_DIR=.*?);", out)[1]
        self.assertIn("LIST.json: ", self.sh("cd %s && %s > /dev/null; %s; true" % (a["worktree"], start, wait)))      # in the background; there is no list
        self.dev({"lane_setup": "pnpm install --offline"})
        self.assertIn("--at %s --setup pnpm\\ install\\ --offline, run" % head, self.sh('bash "$LANE" review a'))
        self.sh("git rm -q dev.json && git commit -qm none")
        self.assertNotIn("verify:", self.sh('bash "$LANE" review b'))
        self.reviewed(b, name="lane-b")
        review = self.reviewed(a)
        for line in ("", "放錯 0/0", "放錯 2", "抓到 3/3", "放錯 2/2", "放錯 0/3", "放錯 2/3", "放錯 4/3", "放錯 3/3 個"):   # 2/3: one not caught, and no item says so
            with open(review, "w") as f:
                f.write("擋合併 0\n應修 0\n小問題 0\n%s\n" % line)
            self.assertIn("lane a is high risk", self.sh('bash "$LANE" merge a b', 1), line)
            self.assertNotIn("lane-b", self.sh("git branch --merged main"))
        self.sh('bash "$LANE" merge --no-check t b')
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
        self.sh('bash "$LANE" merge --no-review "a comment" --no-check t a')
        c, = self.new("main c")                                 # the review of the head itself: K = N lets it in
        self.work(c, "h")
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
        self.sh('bash "$LANE" merge --no-check t c')

    def test_no_review_does_not_let_a_blocking_review_through(self):
        a, b = self.two("true")
        self.reviewed(b, (2, 0, 0), name="lane-b")
        self.assertIn("擋合併 2", self.sh('bash "$LANE" merge --no-review "read the fix" a b', 1))
        self.reviewed(b, name="lane-b")
        self.work(a, "fix")
        out = self.sh('bash "$LANE" merge --no-review "read the fix" a b')
        self.assertIn("lane a: not reviewed (read the fix)", out)
        self.assertEqual(len(self.read(self.lanes(a) + "/unreviewed.log").split("without review")), 2)   # a, not b

    def test_the_same_lane_twice_an_unknown_option_and_no_lane_are_refused(self):
        a, b = self.two("true")
        self.assertIn("twice", self.sh('bash "$LANE" merge a a', 1))
        for args in ("--force a", ""):
            self.assertRegex(self.sh('bash "$LANE" merge ' + args, 1), r"(?m)^lane\.sh merge \[--no-review WHY\] \[--no-check WHY\] NAME")
        self.assertNotIn("--ahead", self.sh('bash "$LANE"', 1))                   # for lane.sh itself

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
        self.assertEqual(self.sh("git worktree list --porcelain").count("worktree "), 3)   # main, a and b
        self.sh('bash "$LANE" merge --no-review test b a', 1)
        self.sh('bash "$LANE" merge --no-review test --no-check t a')

    def test_status_names_merges_by_hand(self):
        a, b, c = self.new("main a b c")
        for lane, name in ((a, "f"), (b, "g"), (c, "h")):
            self.work(lane, name)
        self.reviewed(b, name="lane-b")
        self.sh("git merge -q --no-ff --no-edit lane-a")
        self.sh('bash "$LANE" merge --no-check t b')
        self.sh("git checkout -q -b other && echo o > o && git add o && git commit -qm o && git checkout -q main")
        self.sh("git merge -q --no-ff --no-edit other")                     # not a lane
        self.sh("git merge -q --no-ff -m 'quick fix' lane-c")               # a lane branch, its name not in the message
        out = self.sh('bash "$LANE" status')
        hand = out.split("merged by hand", 1)[1]
        self.assertIn("Merge branch 'lane-a'", hand)
        self.assertIn("quick fix", hand)
        self.assertNotIn("Merge lane-b", hand)
        self.assertNotIn("other", hand.split("piled up:")[0])
        self.assertNotIn("fast-forward", hand)                               # a merge commit is named once
        with open(self.lanes(a) + "/merges.log") as f:
            self.assertIn(self.sh("git rev-parse HEAD~2").strip(), f.read())  # lane.sh's own merge is kept

    def test_status_quiet_without_merges_by_hand_and_names_uncommitted_files(self):
        a, = self.new("main a")
        self.work(a)
        self.reviewed(a)
        self.sh('bash "$LANE" merge --no-check t a')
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

    def test_a_python_that_fails_is_not_a_missing_check(self):
        a, = self.new("main a")
        self.work(a)
        self.reviewed(a)
        self.dev({"check": "true"})
        os.makedirs(self.top + "/bin", exist_ok=True)
        with open(self.top + "/bin/python3", "w") as f:                      # as a traceback ends: exit 1
            f.write("#!/bin/sh\necho 'Traceback (most recent call last):' >&2\nexit 1\n")
        os.chmod(self.top + "/bin/python3", 0o755)
        out = self.sh('PATH="%s/bin:$PATH" bash "$LANE" merge a' % self.top, 1)
        self.assertIn("python3 could not take a lock (1)", out)
        self.assertNotIn("lane-a", self.sh("git branch --merged main"))

    def test_merge_starts_the_log_of_merges_by_hand(self):
        a, b = self.new("main a b")
        self.work(a)
        self.work(b, "g")
        self.reviewed(a)
        os.remove(self.lanes(a) + "/since")                              # lanes made by an older lane.sh
        self.sh('bash "$LANE" merge --no-check t a')
        since = int(self.read(self.lanes(a) + "/since")) - 5              # status, if it started the log, would start it later
        with open(self.lanes(a) + "/since", "w") as f:
            f.write("%d\n" % since)
        self.sh("GIT_COMMITTER_DATE='@%d +0000' git merge -q --no-ff --no-edit lane-b" % since)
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

    # the one door: a branch moves only when the merged files passed the check and every lane has its review

    def test_a_lane_is_checked_beside_its_first_review_and_the_merge_uses_that_check(self):
        a, b = self.two(self.GATE)
        os.remove(self.reviewed(a))
        out = self.sh('bash "$LANE" review a')
        self.assertIn("  check:    the whole check runs beside this review: do not wait for it", out)
        self.assertIn("As soon as it says 擋合併 0 and 應修 0, in the background (timeout 3600000): lane.sh merge a. ", out)
        log = re.search(r"Add the last line of (\S+/a/check-\w{12}\.log) to your hand-back", out).group(1)
        self.until(lambda: self.runs() == ["start"], "the check")
        self.reviewed(a)
        m = self.start("merge a")
        self.until(lambda: "\n  running since " in m.said(), "the merge waits for it")
        self.assertNotIn("lane-a", self.sh("git branch --merged main"))
        self.go()
        out = self.ends(m)
        self.assertEqual(self.runs(), ["start", "end"])                        # once in all
        head = self.sh("git rev-parse lane-a")[:12]
        self.assertIn("Its log: %s. When this command is stopped, the same one finds it again: lane.sh merge a\n" % log, out)
        self.assertIn("  what builds on lane a can start now: lane.sh new --plan FILE %s NAME\n" % head, out)
        self.assertRegex(out, r"(?m)^the check passed: a merged into main, in 0:\d\d$")
        self.assertRegex(out, r"(?m)^merged a into main \(%s\)$" % self.head()[:9])
        self.assertIn("\nnext: lane.sh rm a\n", out)
        self.assertRegex(self.last(a), r"^passed: a merged into main, in 0:\d\d$")
        self.assertRegex(self.read(self.lanes(a) + "/merges.log"), r"^\S+Z %s a %s \d+s -\n$" % (self.head(), head))
        self.nothing_left(a, b)

    def test_a_merge_that_is_stopped_finds_its_check_again(self):
        a, b = self.two(self.GATE)
        for how in (signal.SIGTERM, signal.SIGINT, signal.SIGKILL):
            m = self.start("merge a")
            self.until(lambda: "\n  running since " in m.said(), "the check")
            for pid in self.below(m.pid) if how == signal.SIGKILL else [m.pid]:   # with KILL everything below it at once
                if not self.gone(pid):
                    os.kill(pid, how)
            self.assertNotEqual(m.wait(15), 0)
            left = glob.glob(self.lanes(a) + "/merge.[0-9]*")
            self.assertEqual(len(left), how == signal.SIGKILL, how)             # only one that is killed leaves its folder
        self.until(lambda: "runs now:" not in self.sh('bash "$LANE" status'), "nobody has the lock")
        self.assertRegex(self.sh('bash "$LANE" status'), r"(?m)^a .* reviewed, 擋合併 0: lane\.sh merge a\n    check: running since ")
        self.go()
        self.sh('bash "$LANE" merge a')
        self.assertEqual(self.runs(), ["start", "end"])
        self.assertTrue(os.path.isdir(left[0]))                                 # it may be in use: two hours
        self.age(left[0], 3 * 3600)
        self.sh('bash "$LANE" merge b')
        self.nothing_left(a, b)

    def test_a_check_whose_run_is_killed_is_ended_and_the_next_one_waits_for_that(self):
        a, b = self.two("trap 'sleep 1; echo cleaned >> $OUT/runs; exit 1' TERM; last=; [ ! -e $OUT/go ] || last=1; echo start >> $OUT/runs; "
                        "sleep 60 & echo $! $$ $PPID >> $OUT/left; [ -n \"$last\" ] || wait")
        m = self.start("merge a")
        self.until(lambda: self.runs() == ["start"], "the check")
        self.until(lambda: os.path.exists(self.top + "/out/left") and self.out("left").endswith("\n"), "its processes")
        group = subprocess.run(["ps", "-o", "pgid=", "-p", self.out("left").split()[1]], capture_output=True, text=True).stdout.strip()
        os.kill(self.below(int(self.read(self.logs(a)[0][:-4] + ".pid")))[1], signal.SIGKILL)   # the run cannot say anything any more, nor clean up
        out = self.ends(m, 1)
        self.assertIn("the check ended without a result, nothing merged. Its log: %s. Once more: lane.sh merge a\n" % self.logs(a)[0], out)
        self.assertIn("\n    check: cut off, lane.sh merge a runs it again: ", self.sh('bash "$LANE" status'))
        left, = glob.glob(self.lanes(a) + "/check.[0-9]*")
        self.go()
        self.sh('bash "$LANE" merge --no-review t a')
        self.assertEqual(self.runs(), ["start", "cleaned", "start"])            # as when a check is stopped: time to clean up, and nobody beside it
        for pid in self.out("left").split():
            self.until(lambda: self.gone(pid), "nothing of it runs any more")
        self.until(lambda: self.gone(-int(group)), "nor what ended it")
        self.sh("git worktree lock '%s/work'" % left)                          # as when it is killed in the middle of git worktree add
        self.age(left, 3 * 3600)
        log = os.path.dirname(b["report"]) + "/check-%s.log" % self.sh("git rev-parse lane-b")[:12]
        with open(log, "w") as f:                                             # the computer went off: no exit code either, and another process has that number now
            f.write("the check of b=%s merged into main\nrunning since 09:00: b merged into main\n" % self.sh("git rev-parse lane-b").strip())
        with open(log[:-4] + ".pid", "w") as f:
            f.write("%d\n" % os.getpid())
        self.assertIn("\n    check: cut off, lane.sh merge b runs it again: running since 09:00: b merged into main\n", self.sh('bash "$LANE" status'))
        self.sh('bash "$LANE" merge b')
        self.nothing_left(a, b)

    def test_a_check_that_ignores_the_end_of_its_run_is_killed(self):
        a, b = self.two("trap '' TERM; sleep 60 & echo $! $$ > $OUT/pids; wait")
        self.fix(a)
        self.sh('LANE_TICK=0.001 bash "$LANE" review a')
        self.until(lambda: os.path.exists(self.top + "/out/pids") and self.out("pids").endswith("\n"), "the check")
        os.kill(self.below(int(self.read(self.logs(a)[0][:-4] + ".pid")))[1], signal.SIGKILL)
        for pid in self.out("pids").split():
            self.until(lambda: self.gone(pid), "nothing of it runs any more")
        self.quiet()

    def test_a_branch_that_is_only_called_like_a_lane_is_checked(self):
        a, b = self.two("echo start >> $OUT/runs")
        self.sh("git checkout -q -b lane-keeping")
        self.fix(a)
        self.assertIn("runs beside this review", self.sh('bash "$LANE" review a'))
        self.reviewed(a)
        self.assertIn("the check passed: a merged into lane-keeping", self.sh('bash "$LANE" merge a'))
        self.assertIn("no lane keeping", self.sh('bash "$LANE" merge keeping', 1))
        self.sh("git checkout -q -b lanes")
        self.assertIn("the check passed: b merged into lanes", self.sh('bash "$LANE" merge b'))
        self.assertEqual(self.runs(), ["start", "start"])
        self.sh("git checkout -q -b other main && git commit -q --allow-empty -m o && git checkout -q lane-keeping")
        self.sh("git merge -q --no-ff --no-edit other")                        # "into lane-keeping", but no lane went in
        self.assertNotIn("merged by hand", self.sh('bash "$LANE" status'))

    def test_two_merges_at_once_merge_once(self):
        a, b = self.two(self.GATE)
        c, = self.new("main c")
        self.work(c, "h")
        one = self.start("merge a")
        self.until(lambda: self.runs() == ["start"], "the check")
        two, late = self.start("merge a"), self.start("merge b")
        for m in (two, late):
            self.until(lambda: "waiting, one at a time. Now: lane.sh merge a into main, since " in m.said(), "it says whom it waits for")
        self.assertIn("runs now: lane.sh merge a into main, since ", self.sh('bash "$LANE" status'))
        self.assertIn("has no review", self.sh('bash "$LANE" merge c', 1))        # no waiting to hear that
        self.work(b, "late")
        self.assertIn("lane b: a commit came in after ", self.ends(late, 1))      # nor to hear this
        self.assertEqual(self.runs(), ["start"])
        self.go()
        self.assertIn("\nmerged a into main (", self.ends(one))
        out = self.ends(two)
        self.assertIn("lane a: already in main\n", out)
        self.assertNotIn("merged a", out)
        self.assertEqual(self.sh("git rev-list --merges --count HEAD").strip(), "1")
        self.assertEqual(len(self.read(self.lanes(a) + "/merges.log").splitlines()), 1)
        self.assertEqual(self.runs(), ["start", "end"])

    def test_one_check_at_a_time_and_every_merge_passed_it(self):
        a, b = self.two("trap 'echo end >> $OUT/runs; exit 1' TERM; echo start >> $OUT/runs; sleep 0.3 & wait; echo end >> $OUT/runs")
        c, = self.new("main c")
        self.work(c, "h")
        self.fix(c, "lane-c")
        all_ = [self.start(x) for x in ("merge a", "merge b", "review c", "review c")]
        self.until(lambda: self.runs(), "a check")
        self.sh("until git commit -q --allow-empty -m 'by hand' 2> /dev/null; do sleep 0.02; done")
        for p in all_:
            self.ends(p)
        self.assertEqual(len(self.logs(c)), 1)                                 # two reviews of one commit: one check
        self.quiet()
        self.assertEqual(self.runs(), ["start", "end"] * (len(self.runs()) // 2))
        self.assertRegex(self.last(c), "^passed: c merged into main")
        merges = self.sh("git log --first-parent --merges --format=%T").split()
        self.assertEqual(len(merges), 2)
        for tree in merges:
            self.assertIn(tree + " passed ", self.read(self.lanes(a) + "/checked.log"))
        self.assertIn("by hand", self.sh("git log --first-parent --format=%s"))

    def test_a_new_commit_ends_the_check_and_the_next_one_waits_until_it_cleaned_up(self):
        # stopped, it needs a moment; when it ends by itself it leaves a process behind
        a, b = self.two("trap 'sleep 0.3; echo cleaned >> $OUT/runs; exit 1' TERM; last=; [ ! -e $OUT/go ] || last=1; echo start >> $OUT/runs; "
                        "sleep 60 & echo $! >> $OUT/left; [ -n \"$last\" ] || wait")
        self.fix(a)
        self.sh('LANE_TICK=0.3 bash "$LANE" review a')
        self.until(lambda: self.runs() == ["start"], "the check")
        first = self.logs(a)[0]
        self.go()
        self.work(a, "fix2")
        out = self.sh('bash "$LANE" review a')
        self.assertIn("runs beside this review", out)
        self.until(lambda: self.read(first).splitlines()[-1].startswith("no result: "), "it ends when all is cleaned up, not after 120 rounds", 20)
        self.quiet()
        self.assertEqual(self.runs(), ["start", "cleaned", "start"])
        first, second = (self.read(log).splitlines()[-1] for log in self.logs(a))
        self.assertRegex(first, r"^no result: lane a: a commit came in after \w{12}, or the lane is gone")
        self.assertRegex(second, "^passed: a merged into main")
        for pid in self.out("left").split():
            self.until(lambda: self.gone(pid), "nothing of it runs any more")

    def test_high_leaves_a_lane_that_was_reviewed_as_it_was(self):
        a, b = self.two(self.GATE)
        self.fix(a)
        self.fix(b, "lane-b", "fix-b")
        self.reviewed(a, name="lane-a")
        high = [os.path.dirname(lane["report"]) + "/high" for lane in (a, b)]
        out = self.sh('bash "$LANE" review --high a b')
        self.assertRegex(out, r"(?m)^lane a: nothing new since .*, so --high leaves it as it was; to mark it: lane.sh review --high a$")
        self.assertEqual([os.path.exists(h) for h in high], [False, True])
        self.sh('bash "$LANE" review --high a')      # alone it is meant
        self.assertTrue(os.path.exists(high[0]))

    def test_in_codex_nothing_is_left_in_the_background(self):
        self.env["CODEX_THREAD_ID"] = "x"
        a, b = self.two(self.GATE)
        self.fix(a)
        self.fix(b, "lane-b", "fix-b")
        out = self.sh('bash "$LANE" review --high a b')
        self.assertEqual((out.count("the whole check does not run now"), out.count("mutate.py LIST.json --at"), out.count("directly: wait until it ends")), (2, 2, 2), out)
        self.assertIn("應修 0, directly, and wait until it ends: lane.sh merge a b. ", out)
        block = self.sh('bash "$LANE" new --no-plan x main c')
        self.assertIn("  waiting:  run a long command directly and wait until it ends", block)
        self.assertIn("is killed. No command of over 5 minutes, not the whole check", block)
        self.assertIn("they run at the merge\n", block)
        for text in (out, block):
            for word in ("bg.sh", "beside", "in the background ("):
                self.assertNotIn(word, text)
        self.assertEqual((self.logs(a), self.logs(b)), ([], []))
        for lane, name in ((a, "lane-a"), (b, "lane-b")):
            os.remove(os.path.dirname(lane["report"]) + "/high")
            self.reviewed(lane, name=name)
        i, = self.new("main int")
        out = self.sh('bash "$LANE" merge --no-check unused b', cwd=i["worktree"])
        self.assertRegex(out, r"(?m)^With all lanes in: cd .* && lane\.sh merge int$")
        self.assertEqual((self.logs(i), self.runs()), ([], []))
        self.go()
        self.assertIn("the check passed: a merged into main", self.sh('bash "$LANE" merge a'))        # it starts the check itself and waits
        del self.env["CODEX_THREAD_ID"]
        block = self.sh('bash "$LANE" new --no-plan x main d')
        self.assertRegex(block, r"  waiting:  \S.*/bg\.sh run NAME COMMAND\.\.\., then .*/bg\.sh wait NAME \(.*No command of over 5 minutes, not .* they run beside the review or at the merge\n")

    def test_lanes_reviewed_together_have_one_check_which_the_merge_of_them_uses(self):
        a, b = self.two(self.GATE)
        self.fix(a)
        self.fix(b, "lane-b", "fix-b")
        out = self.sh('bash "$LANE" review a b')
        self.assertEqual(out.count("runs beside this review (one for a b merged together): do not wait"), 2)
        self.assertIn("(timeout 3600000): lane.sh merge a b. ", out)
        self.until(lambda: self.runs() == ["start"], "the check")
        self.assertEqual((len(self.logs(a)), len(self.logs(b))), (1, 0))
        self.assertIn(self.logs(a)[0], out)
        self.reviewed(a)
        self.reviewed(b, name="lane-b")
        m = self.start("merge a b")
        self.until(lambda: "\n  running since " in m.said(), "the merge waits for it")
        self.go()
        self.assertRegex(self.ends(m), r"(?m)^the check passed: a b merged into main, in ")
        self.assertEqual(self.runs(), ["start", "end"])
        self.nothing_left(a, b)

    def test_the_check_beside_a_review_takes_in_what_was_let_in_and_nothing_else(self):
        a, b = self.two("true")
        c, d = self.new("main c d")
        self.work(d, "i")
        self.reviewed(d, (1, 0, 0), "lane-d")                                 # stopped by its review
        self.fix(a)
        out = self.sh('bash "$LANE" review b a c d')                          # c is not written yet: a check without it would be for nothing
        self.assertIn("lane c: no commit yet, so no check starts. When it has one: lane.sh review b a c d again. ", out)
        self.assertEqual(out.count("the whole check does not run now"), 1)    # to the reviewer of a
        self.assertIn("(timeout 3600000): lane.sh merge b a c d (not before each of them has a review that says so). ", out)
        self.assertEqual([self.logs(x) for x in (a, b, c, d)], [[]] * 4)
        self.assertNotIn("Send the review", self.sh('bash "$LANE" review c'))   # nothing to send
        self.work(c, "h")                                                     # never reviewed
        out = self.sh('bash "$LANE" review b a c d')
        self.assertIn("lane b: nothing new since the review of ", out)
        self.assertEqual(out.count("(one for b a c merged together)"), 2)     # said to the reviewers of a and c
        self.assertIn("(timeout 3600000): lane.sh merge b a c. ", out)
        self.quiet()
        self.assertRegex(self.last(b), "^passed: b a c merged into main")
        self.assertEqual([self.logs(x) for x in (a, c, d)], [[], [], []])
        self.assertNotIn("runs beside", self.sh('bash "$LANE" review b d'))   # nothing new in either
        self.assertEqual(len(self.logs(b)), 1)
        self.assertIn("the same name twice", self.sh('bash "$LANE" review a a', 1))

    def test_the_check_beside_a_review_takes_in_a_lane_without_a_check_of_its_own(self):
        a, b = self.new("main a b")
        self.work(a)
        with open(b["worktree"] + "/dev.json", "w") as f:                     # the first check of this repository comes with b
            json.dump({"check": "true"}, f)
        self.work(b, "g")
        out = self.sh('bash "$LANE" review a b')
        self.assertEqual(out.count("(one for a b merged together)"), 2)
        self.assertNotIn('has no "check"', out)
        self.quiet()
        self.assertRegex(self.last(a), "^passed: a b merged into main")

    def test_a_commit_of_tests_alone_lets_the_check_go_on(self):
        a, b = self.two(self.GATE, test_files="t/  *_test.py")
        self.fix(a)
        self.sh('bash "$LANE" review a')
        self.until(lambda: self.runs() == ["start"], "the check")
        first = self.logs(a)[0]
        self.reviewed(a, (0, 1, 0))
        self.sh("mkdir -p t deep && echo x > t/x && echo x > deep/圖_test.py && git add -A && git commit -qm tests", cwd=a["worktree"])
        self.sh('bash "$LANE" review a')
        self.until(lambda: self.last(a).startswith("waiting, one at a time. Now: the check of a merged into main"), "the next one waits")
        time.sleep(0.5)                                                       # ten rounds in which it could have ended
        self.assertEqual(self.runs(), ["start"])
        self.go()
        self.quiet()
        self.assertEqual(self.runs(), ["start", "end", "start", "end"])
        self.assertRegex(self.read(first).splitlines()[-1], "^passed: a merged into main")
        self.assertRegex(self.last(a), "^passed: a merged into main")

    def test_any_other_commit_ends_the_check_also_with_test_files(self):
        a, b = self.two("echo start >> $OUT/runs; exec sleep 60", test_files="t/ *_test.py")
        moves = ("mkdir -p t && echo x > t/x && echo y >> f && git add -A && git commit -qm both",
                 "git mv f f_test.py && git commit -qm moved",                # a file of the program became a test
                 "git commit -q --amend --allow-empty -m other")              # does not come after what is checked
        for i, move in enumerate(moves, 1):
            self.fix(a, file="fix%d" % i)
            self.sh('bash "$LANE" review a')
            self.until(lambda: len(self.runs()) == i, "the check")
            self.sh(move, cwd=a["worktree"])
            self.until(lambda: self.last(a).startswith("no result: lane a: a commit came in after "), move)

    def test_the_review_of_tests_alone_only_asks_for_what_the_last_one_named(self):
        a, b = self.two("true", test_files="t/")
        said = "(a fix of tests alone: is each item of %s done, " % self.reviewed(a, (0, 1, 0))
        self.sh("mkdir t && echo x > t/x && git add -A && git commit -qm tests", cwd=a["worktree"])
        self.assertIn(said, self.sh('bash "$LANE" review a'))
        self.assertIn("(a fix: review only this diff", self.sh('bash "$LANE" review --high a'))   # all is asked again where the risk is high
        self.sh("mkdir t && echo x > t/x && git add -A && git commit -qm tests", cwd=b["worktree"])
        self.work(b, "program")
        self.assertIn("(a fix: review only this diff", self.sh('bash "$LANE" review b'))
        self.quiet()

    def test_what_is_not_a_change_of_tests_alone_for_the_review(self):
        a, b = self.two("true", test_files="t/")
        full = "(a fix: review only this diff"
        def tests(lane, more="true"):
            self.sh("mkdir -p t && echo x >> t/x && %s && git add -A && git commit -qm tests" % more, cwd=lane["worktree"])
        self.reviewed(a, (1, 0, 0))                                           # what blocks is the program: tests alone do not mend it
        tests(a)
        self.assertIn(full, self.sh('bash "$LANE" review a'))
        with open(b["worktree"] + "/dev.json", "w") as f:                     # the lane cannot say itself what counts as tests
            json.dump({"check": "true", "test_files": "*"}, f)
        self.work(b, "program")                                               # commits dev.json too
        self.assertIn(full, self.sh('bash "$LANE" review b'))
        self.quiet()
        self.reviewed(a)
        self.work(a, "program")
        self.assertIn(full, self.sh('bash "$LANE" review a', cwd=b["worktree"]))   # nor for another lane
        self.dev({"check": "true", "test_files": "*"})                        # and dev.json is never one of the tests
        self.assertIn(full, self.sh('bash "$LANE" review b'))
        c, = self.new("main c")
        self.work(c, "h")
        self.reviewed(c, name="lane-c")
        self.sh("git config -f .gitmodules submodule.m.path m && git config -f .gitmodules submodule.m.ignore all && git add .gitmodules && "
                "git update-index --add --cacheinfo 160000,$(git rev-parse HEAD),m && git commit -qm sub", cwd=c["worktree"])
        self.reviewed(c, name="lane-c")
        self.sh("git update-index --cacheinfo 160000,$(git rev-parse HEAD),m && git commit -qm moved", cwd=c["worktree"])
        self.dev({"check": "true", "test_files": "t/"})
        self.sh("git config diff.ignoreSubmodules all")
        self.assertIn(full, self.sh('bash "$LANE" review c'))
        d, = self.new("main d")
        self.work(d, "i")
        self.reviewed(d, name="lane-d")
        self.work(d, "i2")
        self.sh("mkdir -p sub && git config diff.relative true")
        self.assertIn(full, self.sh('bash "$LANE" review d', cwd=self.repo + "/sub"))
        self.quiet()

    def test_a_commit_of_tests_alone_still_stops_the_merge_that_waits(self):
        a, b = self.two(self.GATE, test_files="t/")
        m = self.start("merge a")
        self.until(lambda: self.runs() == ["start"], "the check")
        self.sh("mkdir t && echo x > t/x && git add -A && git commit -qm tests", cwd=a["worktree"])
        self.assertIn("lane a: a commit came in after ", self.ends(m, 1))      # at once: the check is let go on
        self.assertEqual(self.runs(), ["start"])
        self.sh("git commit -q --allow-empty -m moved")                       # nobody needs that check on a new tip any more
        self.until(lambda: self.last(a).startswith("no result: lane a: a commit came in after "), "it ends")
        self.assertEqual(self.runs(), ["start"])
        self.assertNotIn("lane-a", self.sh("git branch --merged main"))

    def test_a_check_in_the_queue_says_whom_it_waits_for_and_goes_when_its_lane_changes(self):
        a, b = self.two(self.GATE)
        self.fix(a)
        self.fix(b, "lane-b")
        self.sh('bash "$LANE" review a')
        self.until(lambda: self.runs() == ["start"], "the check")
        self.sh('bash "$LANE" review b')
        self.until(lambda: self.last(b).startswith("waiting, one at a time. Now: the check of a merged into main, since "), "b waits")
        self.work(b, "late")
        self.until(lambda: self.last(b).startswith("no result: lane b: a commit came in after "), "b goes")
        self.assertEqual(self.runs(), ["start"])
        self.go()
        self.quiet()
        self.assertRegex(self.last(a), "^passed: a merged into main")

    def test_a_check_that_cannot_run_says_why_in_its_last_line(self):
        a, b = self.two("true")
        self.sh("echo other > f && git add f && git commit -qm main")
        self.fix(a)
        self.fix(b, "lane-b")
        self.sh('bash "$LANE" review a')                                        # in conflict with main
        self.quiet()
        self.assertRegex(self.last(a), "^no result: lane a conflicts with main in f, nothing merged")
        self.sh("git checkout -q --detach")
        self.assertRegex(self.sh('bash "$LANE" merge --ahead b=%s' % self.sh("git rev-parse lane-b").strip(), 1), "^no result: no branch is checked out in ")
        self.sh("git checkout -q main")
        self.dev({})
        self.sh('bash "$LANE" merge --no-review t --no-check t b')
        self.assertEqual(self.sh('bash "$LANE" merge --ahead b=%s' % self.sh("git rev-parse lane-b").strip(), 1).splitlines()[-1],
                         "no result: all in main already: b")
        c, = self.new("main c")
        self.work(c, "h")
        self.assertRegex(self.sh('bash "$LANE" merge --ahead c=%s' % self.sh("git rev-parse lane-c").strip(), 1).splitlines()[-1],
                         '^no result: dev.json as merged has no "check"')
        self.nothing_left(a, b, c)

    def test_a_failed_check_merges_nothing_and_the_same_command_checks_again(self):
        a, b = self.two("pwd > $OUT/where; ls > $OUT/files; echo run >> $OUT/runs; for i in $(seq 30); do echo out-$i; done; test ! -e $OUT/fail")
        open(self.top + "/out/fail", "w").close()
        before = self.head()
        out = self.sh('bash "$LANE" merge a b', 1)
        self.assertIn("lane.sh: the check of a b merged into main failed: OUT=", out)
        self.assertIn("    out-11\n", out)
        self.assertNotIn("out-10\n", out)                                      # the last 20 lines
        kept = re.search(r"lane.sh: nothing merged\. All of its output: (\S+/check-\w{12}\.log)\n", out).group(1)
        self.assertIn("out-10\n", self.read(kept))
        for said in ("in its own worktree: git merge main, fix, commit; then lane.sh review NAME", "need not wait: lane.sh merge NAME...\n",
                     "The same command runs the check once more: lane.sh merge a b\n", "never with git merge\n", "lane.sh merge --no-check WHY a b\n"):
            self.assertIn(said, out)
        self.assertEqual(self.head(), before)
        self.assertFalse(os.path.exists(self.lanes(a) + "/merges.log"))
        self.nothing_left(a, b)
        self.assertNotIn(self.out("where").strip(), (self.repo, a["worktree"], b["worktree"]))
        os.remove(self.top + "/out/fail")
        # another time than the first, or the merge commit would be the same one when it is in the same second
        out = self.sh('GIT_COMMITTER_DATE=2030-01-01T00:00:00Z bash "$LANE" merge a b')
        self.assertEqual(self.runs(), ["run", "run"])
        self.assertEqual(out.count("waiting for the check: "), 1)              # it waits, though the log of the first time is there
        self.assertIn(". It failed on the same files before, so it fails now and then: %s\n" % kept, out)
        self.assertTrue({"f", "g"} <= set(self.out("files").split()))          # on both together
        self.assertEqual(self.sh("git log --first-parent --format=%s -2").split("\n")[:2], ["Merge lane-b", "Merge lane-a"])
        log = self.read(self.lanes(a) + "/merges.log").splitlines()
        self.assertEqual([re.sub(r"^\S+Z \w{40} (.*) \d+s -$", r"\1", l) for l in log], ["%s %s" % (n, self.sh("git rev-parse lane-" + n)[:12]) for n in "ab"])
        self.assertIn("next: lane.sh rm a b\n", out)
        self.nothing_left(a, b)
        self.assertNotIn("merged by hand", self.sh('bash "$LANE" status'))
        self.sh('bash "$LANE" rm a b')
        self.assertTrue(os.path.isfile(kept))                                  # the output of the failure outlives the lanes

    def test_the_check_sees_the_merged_result_not_the_lane(self):
        a, b = self.two("ls > $OUT/files; test ! -e f || test ! -e g")          # each alone passes, together they break
        self.sh("git checkout -q --detach HEAD~1", cwd=a["worktree"])          # wherever the lane's own worktree is
        self.sh('bash "$LANE" merge a')
        self.assertIn("f", self.out("files").split())
        before = self.head()
        self.assertIn("the check of b merged into main failed", self.sh('bash "$LANE" merge b', 1))   # b is behind main
        self.assertEqual(self.head(), before)

    def test_a_pass_counts_for_a_day_and_for_exactly_these_files(self):
        a, b = self.two("echo start >> $OUT/runs")
        before, record = self.head(), self.lanes(a) + "/checked.log"
        ahead = 'bash "$LANE" merge --ahead a=' + self.sh("git rev-parse lane-a").strip()
        self.sh(ahead)
        self.assertEqual(self.head(), before)                                  # the check moves nothing
        tree = self.read(record).split()[0]

        def passed(ago):
            with open(record, "w") as f:
                f.write("%s passed %d 400 a\n" % (tree, time.time() - ago))
        passed(86400 + 5)
        self.sh(ahead)
        self.assertEqual(self.runs(), ["start"] * 2)
        passed(3600 + 5)
        self.assertRegex(self.sh(ahead).splitlines()[-1], r"^passed 60 min ago: a merged into main, in 6:40\. ")   # not once more
        out = self.sh('bash "$LANE" merge a')
        said = re.search(r"(?m)^the check passed 60 min ago: a merged into main, in 6:40\. That is 6 of the 10 minutes it may take: (.+)$", out)
        self.assertTrue(said and os.path.isfile(said.group(1)), out)
        self.assertEqual(self.runs(), ["start"] * 2)
        self.sh('bash "$LANE" merge b')                                         # main with a and b is not what passed
        self.assertEqual(self.runs(), ["start"] * 3)

    def test_no_check_only_lets_through_what_failed_and_is_recorded(self):
        a, b = self.two("echo start >> $OUT/runs; test ! -e $OUT/fail")
        open(self.top + "/out/fail", "w").close()
        self.assertIn("needs a reason", self.sh('bash "$LANE" merge --no-check "" a', 1))
        said = "--no-check is only for files whose check failed in the last 24 hours, and these were not checked yet. Nothing merged: lane.sh merge a\n"
        self.assertIn(said, self.sh('bash "$LANE" merge --no-check "docs only" a', 1))
        self.assertEqual(self.runs(), [])
        self.reviewed(b, name="lane-b")
        out = self.sh('bash "$LANE" merge a', 1)
        self.assertIn("then lane.sh review a. ", out)
        record = self.lanes(a) + "/checked.log"
        text = self.read(record)
        with open(record, "w") as f:                                           # as if it had failed two days ago
            f.write(re.sub(r"(failed|shown) (\d+)", lambda m: "%s %d" % (m[1], int(m[2]) - 2 * 86400), text))
        self.assertIn(said, self.sh('bash "$LANE" merge --no-check "docs only" a', 1))
        with open(record, "w") as f:
            f.write(text)
        out = self.sh('bash "$LANE" merge --no-check "docs only" a')
        self.assertRegex(out, r"(?m)^merged a into main \(\w{9}\), without check: docs only$")
        log = self.read(self.lanes(a) + "/unreviewed.log")
        self.assertRegex(log, r"(?m)Z a %s into main without check: docs only$" % self.sh("git rev-parse lane-a")[:12])
        self.assertNotIn("without review", log)
        os.remove(self.top + "/out/fail")
        self.sh('bash "$LANE" merge --ahead b=' + self.sh("git rev-parse lane-b").strip())
        self.sh('bash "$LANE" merge --no-check unused b')                       # it passed: there is nothing to leave out
        self.assertNotIn("unused", self.read(self.lanes(a) + "/unreviewed.log"))

    def test_dev_json_is_read_from_the_merged_files(self):
        a, = self.new("main a")
        self.work(a)
        self.reviewed(a)
        for data, said in (("{not json", "dev.json as merged: Expecting"), ("[1]", "dev.json as merged: not a JSON object"),
                           ({"check": 1}, '"check" must be a text that is not empty'), ({"check": " "}, '"check" must be a text'),
                           ({"check": None}, '"check" must be a text'), ('{"check": "echo \\ud800"}', '"check": '),   # valid JSON, not UTF-8
                           ({"check": "true", "check_minutes": "15"}, 'check_minutes in dev.json as merged is "15": it must be whole minutes, and above 10 with the reason, as in "15: why"'),
                           ({}, 'dev.json as merged has no "check", nothing merged. At the top of the repository, committed: {"check": "')):
            self.dev(data)
            self.assertIn(said, self.sh('bash "$LANE" merge a', 1), data)
            self.assertNotIn("lane-a", self.sh("git branch --merged main"), data)
        self.work(a, "fix")
        self.assertIn('\ndev.json has no "check", so lane.sh merge will refuse. At the top of the repository, committed: ', self.sh('bash "$LANE" review a'))
        self.assertEqual(self.logs(a), [])
        self.nothing_left(a)

    def test_a_check_that_a_signal_ends_and_a_lane_git_cannot_read(self):
        a, b = self.two("kill -9 $$")
        self.work(a, "more")
        out = self.sh('bash "$LANE" merge --no-review "read it" a', 1)
        self.assertIn("lane.sh: the check ended with 137, perhaps because of signal 9 (9: often the computer had no memory left)", out)
        self.assertIn("Not code? lane.sh merge --no-review read\\ it --no-check WHY a\n", out)
        os.rename(b["worktree"] + "/.git", b["worktree"] + "/.gone")
        self.assertIn("lane b: git status fails in ", self.sh('bash "$LANE" merge b', 1))
        os.rename(b["worktree"] + "/.gone", b["worktree"] + "/.git")
        self.sh('bash "$LANE" merge --no-review r a b', 1)
        out = self.sh('bash "$LANE" merge --no-review r --no-check c a b | sed 1q')   # nobody reads the rest: both are written down all the same
        self.assertNotIn("nothing merged", out)
        self.assertEqual([x.split()[2] for x in self.read(self.lanes(a) + "/merges.log").splitlines()], ["a", "b"])
        self.assertEqual(self.sh("git log --first-parent --format=%s -1").strip(), "Merge lane-b")

    def test_a_check_that_ends_what_it_started_with_kill_0_has_its_own_result(self):
        a, b = self.two("true")
        ahead = 'LANE_TICK=0.001 bash "$LANE" merge --ahead a=' + self.sh("git rev-parse lane-a").strip()   # the sleep ignores TERM too: 120 rounds, then KILL
        for check, want in (("trap 'trap \"\" TERM; kill 0' EXIT; true", "passed: "), ("trap '' TERM; sleep 30 & kill 0; true", "passed: "),
                            ("trap '' TERM; sleep 30 & kill 0; exit 3", "failed: "), ("kill $$; true", "failed: "),
                            ("exit 255", "failed: "), ("exit 160", "failed: ")):
            self.dev({"check": check})
            out = self.sh(ahead + " || true")
            self.assertTrue(out.splitlines()[-1].startswith(want), check + "\n" + out)
            if want == "failed: ":
                log = self.read(re.search(r"All of its output: (\S+)", out.splitlines()[-1]).group(1))
                self.assertEqual("lane.sh: the check ended with 143, perhaps because of signal 15 " in log, "$$" in check, check + "\n" + log)
                self.assertEqual("signal" in log, "$$" in check, check + "\n" + log)
        self.nothing_left(a, b)

    def test_a_lane_that_changes_the_check_is_checked_by_its_own(self):
        a, b = self.two("echo old >> $OUT/runs")
        with open(a["worktree"] + "/dev.json", "w") as f:
            json.dump({"check": "echo new >> '%s/out/runs'" % self.top, "check_minutes": "15: the browser tests"}, f)
        self.sh("git commit -qam check", cwd=a["worktree"])
        self.reviewed(a)
        out = self.sh('bash "$LANE" merge a')
        self.assertEqual(self.runs(), ["new"])
        self.assertIn("\ncheck_minutes in dev.json went from 10 to 15 with this merge: tell the user\n", out)
        self.assertRegex(out, r"(?m)^check in dev\.json went from OUT=.*; echo old >> \$OUT/runs to echo new >> .* with this merge: tell the user$")
        self.assertNotIn("in dev.json went", self.sh('bash "$LANE" merge b'))   # said once, by the merge that brings it in
        self.assertIn(", 15 minutes at most, last time 0:", self.read(self.logs(b)[0]))
        c, = self.new("main c")
        with open(c["worktree"] + "/dev.json", "w") as f:
            json.dump({"check": "echo new >> '%s/out/runs'" % self.top, "check_minutes": "20: more of them"}, f)
        self.sh("git commit -qam minutes", cwd=c["worktree"])
        out = self.sh('bash "$LANE" merge --no-review read c', cwd=self.repo + "/node_modules")   # from any folder of the checkout
        self.assertIn("\ncheck_minutes in dev.json went from 15 to 20 with this merge: tell the user\n", out)
        self.assertNotIn("check in dev.json went", out)

    def test_check_minutes_is_a_whole_number_and_above_ten_has_a_reason(self):
        with open(LANE, encoding="utf-8") as f:
            minutes = re.search(r"(?ms)^minutes\(\)\{.*?^\}", f.read()).group(0)
        for value, want in (("", "10"), ("1", "1"), ("10", "10"), ("9: x", "9"), ("15: the browser tests", "15"), ("15：瀏覽器", "15"), ("999: w", "999"),
                            ("0", ""), ("-1", ""), ("x", ""), ("1.5", ""), ("11", ""), ("11:", ""), ("11: ", ""), ("1000: w", ""), ("15 why", ""), (" 5", "")):
            r = subprocess.run(["bash", "-c", "set -euo pipefail\n%s\nminutes \"$1\"" % minutes, "_", value], capture_output=True, text=True)
            self.assertEqual((r.stdout.strip(), r.returncode), (want, 0 if want else 1), value)

    def test_a_check_over_its_minutes_is_ended_with_all_it_started(self):
        # it and its child ignore TERM: only KILL ends them
        a, b = self.two("trap '' TERM; sleep 60 & echo $! $$ > $OUT/pids; wait", check_minutes="1")
        with open(self.lanes(a) + "/checked.log", "w") as f:
            f.write("0 passed %d 61 z\n" % time.time())
        out = self.sh('LANE_TICK=0.001 bash "$LANE" merge a', 1)                 # a minute is 60 rounds
        said = re.search(r"lane\.sh: ended after 1 minutes, the most it may take \(check_minutes in dev\.json\)\. The last that passed took 1:01\. "
                         r"What hangs, or became slow\? (\S+/faster-checks\.md), 「(.+)」\n", out)
        self.assertTrue(said and "\n## %s\n" % said.group(2) in self.read(said.group(1)), out)
        pids = self.out("pids").split()
        self.assertEqual(len(pids), 2)
        for pid in pids:
            self.until(lambda: self.gone(pid), "nothing of it runs any more")
        self.assertRegex(self.read(self.lanes(a) + "/checked.log"), r"(?m)^\w{40} failed \d+ check-\w{12}\.log a$")
        self.assertNotIn("lane-a", self.sh("git branch --merged main"))
        self.nothing_left(a, b)

    def test_a_check_over_its_minutes_names_its_slowest_step(self):
        # the last line is what run_tests.py prints when it is stopped
        self.two("trap 'echo \"stopped: 15 checks in 40 s, problems in api, web; slowest: web-e2e 39 s, api 4 s\"; exit 143' TERM; "
                 "echo 'slower than the limit; slowest: old 9 s'; sleep 60 & wait", check_minutes="1")
        out = self.sh('LANE_TICK=0.02 bash "$LANE" merge a', 1)
        self.assertRegex(out, r"lane\.sh: ended after 1 minutes, .* The slowest step: web-e2e, 39 s, 65% of that time\. Make it shorter: \S+/faster-checks\.md, 「.+」\n")
        self.assertNotIn("What hangs", out)

    def test_a_step_that_ended_before_the_one_that_hangs_is_not_called_slow(self):
        with open(LANE, encoding="utf-8") as f:
            slowest = re.search(r"(?ms)^slowest\(\)\{.*?^\}", f.read()).group(0)
        stopped = "stopped: 9 checks in 40 s; slowest: api 30 s, web 3 s\n"
        for text, want in ((stopped, True), (stopped + "\nlane.sh: the check ended with 143\n/a b/lane.sh: line 3: kill: no such process\n", True),
                           ("passed: 9 checks in 40 s; slowest: api 30 s, web 3 s\n", False), (stopped + "smoke: waiting for the server\n", False),
                           ("stopped: 0 checks in 0 s\n", False), ("", False)):
            with open(self.top + "/out", "w") as f:
                f.write(text)
            r = subprocess.run(["bash", "-c", slowest + "\nslowest \"$1\" 1", "_", self.top + "/out"], capture_output=True, text=True)
            self.assertEqual((r.stdout, r.stderr), ("The slowest step: api, 30 s, 50% of that time. Make it shorter:" if want else "", ""), text)

    # a whole check that stays slow

    SLOW = "the whole check is slow: the last ones took"
    GUIDE = os.path.join(os.path.dirname(os.path.realpath(LANE)), "..", "references", "faster-checks.md")

    def passes(self, lane, *secs):
        """checked.log: passes of SECS seconds (None: a failure), one after the other"""
        with open(self.lanes(lane) + "/checked.log", "w") as f:
            for n, sec in enumerate(secs):
                f.write("%040d %s\n" % (n, "failed %d check-1.log a" % time.time() if sec is None else "passed %d %d a b" % (time.time(), sec)))

    def says(self, cmd="status", cwd=None):
        return self.SLOW in self.sh('bash "$LANE" ' + cmd, cwd=cwd)

    def test_from_when_on_a_check_is_slow(self):
        a, = self.new("main a")
        for want, secs in ((False, ()), (False, (240,)), (False, (240, 240)), (True, (180, 180, 180)), (False, (179, 180, 180)), (False, (180, 180, 179)),
                           (True, (240, 9, 240, 24, 240)),                      # what passed before is not run again: short ones between
                           (True, (240, None, 240, None, None, 240)), (False, (240, None, None, None, 240)),    # a failure is no slow pass
                           (False, (240, 240, 9, 9, 9, 240)), (False, (240, 240, 240, 100))):                   # that was long ago; the last one was not
            self.passes(a, *secs)
            self.assertEqual(self.says(), want, secs)
        self.passes(a, 240, 240, 240)
        self.dev({"check": "true", "check_minutes": "30: containers"})           # more time to run in does not make it silent
        self.assertTrue(self.says())

    def test_it_is_said_where_it_is_read_and_the_command_works_as_printed(self):
        a, b = self.two("true")
        self.passes(a, 240, 245, 241)
        r = subprocess.run(["bash", LANE, "new", "--no-plan", "test", "main", "c"], cwd=self.repo, env={**ENV, **self.env}, capture_output=True, text=True)
        self.assertNotIn(self.SLOW, r.stdout)
        self.assertRegex(r.stderr, r"^%s 4:00 4:05 4:01, and over 3 minutes somebody waits for it\.\n  next, " % self.SLOW)
        self.assertRegex(self.sh('bash "$LANE" status', cwd=b["worktree"]), r"^lanes of .*\n%s.*\n  next, .*/faster-checks\.md main faster-checks\n" % self.SLOW)   # from a lane too: a new one comes from main
        self.sh('bash "$LANE" merge --ahead a=' + self.sh("git rev-parse lane-a").strip())
        tree = self.read(self.lanes(a) + "/checked.log").split("\n")[-2].split()[0]
        self.passes(a, 240, 245)
        with open(self.lanes(a) + "/checked.log", "a") as f:
            f.write("%s passed %d 241 a\n" % (tree, time.time()))
        out = self.sh('bash "$LANE" merge a')
        self.assertRegex(out, r"(?m)^next: lane\.sh rm a\n" + self.SLOW + r".* What they printed: \S+/passed-\*\.log\n")
        command = re.search(r"(?m)^  next, beside any other work, without asking \(tell the user at the end\): (\S+/lane\.sh new --plan (\S+) main faster-checks)\n"
                            r"  and an implementer with that block: ", out)
        self.assertTrue(command, out)
        block = self.sh("bash " + command.group(1), cwd=b["worktree"])           # as printed, and from a lane: still made from main
        self.assertEqual(self.sh("git rev-parse lane-faster-checks main").split()[0], self.head())
        self.assertRegex(block, r"(?m)^  done:     every item under 驗收題目 or Review Focus in %s " % re.escape(command.group(2)))
        self.assertNotIn(self.SLOW, block)

    def test_a_merge_into_a_lane_says_nothing_of_it(self):
        self.two("true")
        all_, = self.new("main all")
        self.passes(all_, 240, 240, 240)
        self.assertFalse(self.says("merge a", all_["worktree"]))                 # no check ran for this

    def test_it_is_quiet_while_somebody_works_on_it_and_a_month_after(self):
        a, b = self.two("true")
        self.dev({"check": "true"})
        self.passes(a, 400, 300, 240)
        self.new("--plan '%s' main forgotten" % self.GUIDE)
        os.utime(self.lanes(a) + "/forgotten/plan", (time.time() - 9 * 86400,) * 2)
        lane, = self.new("--plan '%s' main other-name" % self.GUIDE)             # by its plan, not by its name
        self.assertFalse(self.says())
        plan = os.path.dirname(lane["report"]) + "/plan"
        os.utime(plan, (time.time() - 24 * 3600 + 300,) * 2)
        self.assertFalse(self.says())
        os.utime(plan, (time.time() - 24 * 3600 - 300,) * 2)
        out = self.sh('bash "$LANE" status')                                     # nobody finished it: that lane, not another one of the same name
        self.assertIn("\n  lane other-name was made for this more than a day ago: bring it in, or lane.sh rm other-name\n", out)
        self.assertNotIn("  next, beside", out)
        self.work(lane, "note.md")
        self.reviewed(lane, name="lane-other-name")
        all_, = self.new("main all")
        out = self.sh('bash "$LANE" merge other-name', cwd=all_["worktree"])     # collected first: it counts all the same
        self.assertNotIn("faster check", out)                                    # but not before it is in the main branch
        self.quiet()                                                             # the check of lane all, on its own
        self.assertNotIn("faster check", self.sh('bash "$LANE" merge a'))        # any other lane
        self.assertNotIn("looked", self.read(self.lanes(a) + "/checked.log"))
        self.passes(a, 400, 300, 240)
        self.sh('bash "$LANE" rm other-name forgotten')
        self.assertTrue(self.says())
        self.sh('bash "$LANE" merge --ahead all=' + self.sh("git rev-parse lane-all").strip())
        log = self.read(self.lanes(a) + "/checked.log").rstrip("\n").split("\n")
        with open(self.lanes(a) + "/checked.log", "w") as f:                     # its own check took 200 s; one of other files that passed after it, 500
            f.write("\n".join(log[:-1] + [re.sub(r"^(\S+ passed \d+) \d+", r"\1 200", log[-1]), "%040d passed %d 500 b" % (7, time.time())]) + "\n")
        out = self.sh('bash "$LANE" merge all')
        self.assertIn("lane other-name was for a faster check. The last whole checks took 6:40 5:00 4:00 3:20 8:20: tell the user what it brought", out)
        self.assertRegex(self.read(self.lanes(a) + "/checked.log"), r"\n- looked \d+ 200 other-name\n$")
        self.assertFalse(self.says())
        self.assertNotIn("faster check", self.sh('bash "$LANE" merge b'))        # said and written once
        self.assertEqual(self.read(self.lanes(a) + "/checked.log").count("- looked "), 1)

    def looked(self, lane, days, then, *secs):
        """three slow passes, a lane for a faster check DAYS ago when the check took THEN seconds, passes of SECS after it"""
        self.passes(lane, 400, 400, 400)
        with open(self.lanes(lane) + "/checked.log", "a") as f:
            f.write("- looked %d %d x\n" % (time.time() - days * 86400, then))
            for n, sec in enumerate(secs):
                f.write("%040d passed %d %d a\n" % (n + 10, time.time(), sec))

    def test_a_check_that_grows_again_is_said_in_the_quiet_month_too(self):
        a, = self.new("main a")
        for want, days, then, secs in ((False, 1, 200, ()), (False, 1, 200, (299, 299, 299)), (True, 1, 200, (300, 300, 300)), (False, 1, 200, (300, 300)),
                                       (True, 1, 200, (200, 300, 200, 310, 300)), (False, 1, 90, (179, 179, 179)), (False, 1, 116, (175, 175, 175)), (True, 1, 90, (180, 180, 180)),
                                       (False, 29.98, 200, (210, 210, 210)), (True, 30.02, 200, (210, 210, 210)), (False, 31, 200, (210, 210))):
            self.looked(a, days, then, *secs)
            self.assertEqual(self.says(), want, (days, then, secs))

    def test_without_a_check_no_seconds_are_written_down(self):
        a, = self.new("main a")
        lane, = self.new("--plan '%s' main fast" % self.GUIDE)
        self.passes(a, 400, 400, 400)
        self.work(lane, "note.md")
        self.reviewed(lane, name="lane-fast")
        self.sh('bash "$LANE" merge --no-check "docs only" fast')
        self.assertRegex(self.read(self.lanes(a) + "/checked.log"), r"\n- looked \d+ 0 fast\n$")

    def test_the_command_works_from_a_folder_with_a_space(self):
        a, = self.new("main a")
        self.passes(a, 240, 240, 240)
        shutil.copytree(os.path.join(os.path.dirname(os.path.realpath(LANE)), ".."), self.top + "/my plugin", ignore=shutil.ignore_patterns("__pycache__"))
        out = self.sh('bash "%s/my plugin/scripts/lane.sh" status' % self.top)
        command = re.search(r"(?m)^  next, .*?: (.*faster-checks)$", out).group(1)
        self.assertIn("lane faster-checks", self.sh(command))

    def test_a_note_that_nobody_reviewed_does_not_make_it_quiet(self):
        a, = self.new("main a")
        self.dev({"check": "true"})
        lane, = self.new("--plan '%s' main fast" % self.GUIDE)
        self.passes(a, 240, 240, 240)
        self.work(lane, "note.md")
        self.sh('bash "$LANE" merge --no-review "text only" fast')
        self.assertNotIn("looked", self.read(self.lanes(a) + "/checked.log"))
        self.sh('bash "$LANE" rm fast')
        self.passes(a, 240, 240, 240)
        self.assertTrue(self.says())

    def test_a_lane_for_a_faster_check_is_high_risk_and_a_note_about_it_is_not(self):
        lane, = self.new("--plan '%s' main fast" % self.GUIDE)
        a, = self.new("main a")
        high = os.path.dirname(lane["report"]) + "/high"
        self.work(lane, "note.md")
        self.work(a, "run_tests.py")
        self.assertNotIn("verify:", self.sh('bash "$LANE" review fast a'))
        self.assertFalse(os.path.exists(high))
        self.work(lane, "run_tests.py")
        self.assertIn("  verify:   high risk: plant 3 or more mistakes of your own in the program, where the tests that this diff moves, ", self.sh('bash "$LANE" review fast'))
        self.assertIn("  verify:   high risk: plant 3 or more mistakes of your own in this diff, without ", self.sh('bash "$LANE" review --high a'))
        os.remove(high)
        self.work(lane, "note2.md")                                              # the last commit is text, the one before was not
        self.sh("mkdir sub && git config diff.relative true")
        self.sh('bash "$LANE" review fast', cwd=self.repo + "/sub")              # from a folder without any of its files
        self.assertTrue(os.path.exists(high))
        self.sh("git config --unset diff.relative")
        os.remove(high)                                                          # as if it never went through review
        self.reviewed(lane, name="lane-fast")
        self.assertIn("lane fast is high risk", self.sh('bash "$LANE" merge fast', 1))

    def test_what_the_last_five_passes_printed_is_kept(self):
        a, b = self.two("echo 41 passed")
        for n in range(6):
            path = self.lanes(a) + "/passed-old%d.log" % n
            open(path, "w").close()
            os.utime(path, (n + 1, n + 1))
        self.sh('bash "$LANE" merge a')
        tree = self.read(self.lanes(a) + "/checked.log").split()[0]
        kept = sorted(os.path.basename(p) for p in glob.glob(self.lanes(a) + "/passed-*.log"))
        self.assertEqual(kept, sorted(["passed-%s.log" % tree[:12]] + ["passed-old%d.log" % n for n in (2, 3, 4, 5)]))
        self.assertEqual(self.read(self.lanes(a) + "/passed-%s.log" % tree[:12]), "41 passed\n")
        self.nothing_left(b)

    # which groups of the list can start now

    def plan(self, *tasks, name="plan", head=""):
        """a plan with TASKS (path, needs, or the whole line); its path"""
        with open(self.top + "/%s.md" % name, "w", encoding="utf-8") as f:
            f.write("# Plan\n\n%s\n\n## 驗收題目\n\n1. q\n\n" % head + "".join(
                "### Task %d: t\n\n%s- %s\n\n" % (n, "- Create: `%s`\n" % path if path else "", needs if ":" in needs else "Needs: " + needs) for n, (path, needs) in enumerate(tasks, 1)))
        return f.name

    def beside(self, out):
        """{name of the lane: BASE of its command} that OUT says can start"""
        found = {name: base for line in re.findall(r"(?m)^    (\S+/lane\.sh new --plan .*)$", out) for *_, base, name in [shlex.split(line)]}
        self.assertEqual(("can start now, in this order" in out, "nothing in the plans can start now" in out), (bool(found), not found), out)
        return found

    def now(self):
        return self.beside(self.sh('bash "$LANE" status'))

    def at(self, lane):
        return self.sh("git rev-parse --short=12 lane-" + lane).strip()

    def says_review(self, lane, first, head=None):
        with open("%s/review-%s.md" % (os.path.dirname(lane["report"]), head or self.sh("git rev-parse --short=12 HEAD", cwd=lane["worktree"]).strip()), "w", encoding="utf-8") as f:
            f.write("擋合併 %d\n應修 %d\n小問題 0\n" % first)

    def test_a_worktree_that_git_could_not_add_is_tried_again(self):
        """git worktree add stops when another worktree goes while it looks at them all; it has made the branch by then"""
        git = shutil.which("git")
        with open(self.top + "/bin/git", "w") as f:
            f.write('''#!/bin/bash
[ "$1 $2" = "worktree add" ] || exec %s "$@"
echo x >> "%s/adds"; [ "$(wc -l < "%s/adds")" -gt "$(cat "%s/bad")" ] || {
  [ "$4" != -B ] || %s branch -f "$5" "$7"; echo "fatal: Invalid path" >&2; exit 128; }
exec %s "$@"
''' % (git, self.top, self.top, self.top, git, git))
        os.chmod(self.top + "/bin/git", 0o755)
        def fail(times):
            for name, text in (("adds", ""), ("bad", str(times))):
                with open(self.top + "/" + name, "w") as f:
                    f.write(text)
        self.dev({"check": "true"})
        fail(2)
        a, = self.new("main a")
        self.work(a)
        fail(2)
        self.assertIn("merged a into main", self.sh('bash "$LANE" merge --no-review test a'))
        fail(9)
        self.assertIn("git worktree add failed: fatal: Invalid path", self.sh('bash "$LANE" new --no-plan test main b', want=1))
        self.assertEqual(self.sh("git branch --list lane-b"), "")
        fail(0)

    def test_a_group_starts_when_what_it_waits_for_is_handed_in(self):
        chain = [("a%d.x" % n, "Task %d" % (n - 1) if n > 1 else "none") for n in range(1, 13)]   # four groups in a row
        self.dev({"check": "true"})
        plan = self.plan(*chain)
        a, = self.new("--plan %s main task-1-2-3" % plan)
        self.assertEqual(self.now(), {})
        self.assertIn("  Task 4, Task 5, Task 6: waits until these are in review: task-1-2-3\n", self.sh('bash "$LANE" status'))
        self.work(a, "a1.x")
        self.assertEqual(self.now(), {})                                                 # a commit is not a hand-in
        out = self.sh('bash "$LANE" review task-1-2-3')
        self.assertEqual(self.beside(out), {"task-4-5-6": self.at("task-1-2-3")})
        self.sh(re.search(r"(?m)^    (.* task-4-5-6)$", out).group(1))                    # as printed
        b = {"worktree": self.lanes(a) + "/task-4-5-6/tree", "report": self.lanes(a) + "/task-4-5-6/report.md"}
        self.work(b, "a4.x")
        out = self.sh('bash "$LANE" review task-4-5-6')
        self.assertEqual(self.beside(out), {})                                           # two under it that nobody reviewed
        self.assertIn("  Task 7, Task 8, Task 9: waits for the review of all but one of: task-1-2-3, task-4-5-6\n", out)
        open(os.path.dirname(a["report"]) + "/review-%s.md" % self.at("task-1-2-3"), "w").close()
        self.assertEqual(self.now(), {})                                                 # an empty file is no report
        self.says_review(a, (1, 0))                                                      # reported, whatever it says
        self.assertEqual(self.now(), {"task-7-8-9": self.at("task-4-5-6")})
        self.quiet()

    def test_what_is_merged_or_marked_done_is_no_longer_waited_for(self):
        self.dev({"check": "true"})
        a, = self.new("--plan %s main task-1" % self.plan(("a.x", "none"), ("b.x", "Task 1"), ("c.x", "none"), ("d.x", "Task 3"), head="已完成：Task 3"))
        self.work(a, "a.x")
        self.reviewed(a, name="lane-task-1")
        out = self.sh('bash "$LANE" merge task-1')
        self.assertEqual(self.beside(out[out.index("merged task-1 into main"):]).keys(), {"task-2", "task-4"})
        self.assertEqual(self.now(), {"task-2": "main", "task-4": "main"})
        self.assertIn("places 4, free 4", self.sh('bash "$LANE" status'))                  # 4 when nothing says how many; one that is in has none
        self.sh("echo x > b.x && git add b.x && git commit -qm b", cwd=a["worktree"])
        self.assertEqual(self.now().keys(), {"task-4"})                                    # new work in it: open again
        self.sh("git reset -q --hard HEAD~", cwd=a["worktree"])
        self.sh('bash "$LANE" rm task-1')
        self.assertEqual(self.now() if glob.glob(self.lanes(a) + "/*/base") else {}, {})  # no lane and no "plans": nothing to look at
        self.sh("cp ../plan.md . && git add plan.md")
        self.dev({"check": "true", "plans": "plan.md"})
        self.assertEqual(self.now().keys(), {"task-1-2", "task-4"})                       # another file: its merges are not known

    def test_a_lane_that_is_in_holds_back_nothing(self):
        self.dev({"check": "true"})
        a, = self.new("--plan %s main task-1" % self.plan(("a.x", "none"), ("b.x", "none")))
        self.work(a, "b.x")                                                              # it changed more than its plan says
        self.reviewed(a, name="lane-task-1")
        self.assertIn("  Task 2: changes a file that task-1 changes\n", self.sh('bash "$LANE" status'))    # reviewed, but 2 does not build on it
        self.sh('bash "$LANE" merge task-1')
        self.assertEqual(self.now(), {"task-2": "main"})

    def test_what_went_into_another_branch_is_not_there_for_main(self):
        self.dev({"check": "true"})
        plan = self.plan(("a.x", "none"), ("b.x", "Task 1"), ("c.x", "none"))
        integ, = self.new("main integ")
        a, = self.new("--plan %s lane-integ task-1" % plan)
        self.work(a, "a.x")
        self.reviewed(a, name="lane-task-1")
        self.sh('bash "$LANE" merge task-1', cwd=integ["worktree"])
        self.assertEqual(self.now(), {"task-3": "main"})
        self.sh("git switch -q -c other lane-integ && git switch -q main")
        self.sh('bash "$LANE" rm integ; git worktree remove --force "%s"; git branch -qD lane-integ; rm -rf "%s"' % (integ["worktree"], os.path.dirname(integ["worktree"])))
        self.assertEqual(self.now(), {"task-3": "main"})                                 # no open lane has it now
        self.sh("echo 1 > '%s/places' && bash \"$LANE\" new --plan %s main task-3" % (self.lanes(a), plan))
        self.assertIn("  Task 2: waits for Task 1 (merged into another branch)\n", self.sh('bash "$LANE" status'))
        self.sh("rm '%s/places' && git merge -q other" % self.lanes(a))
        self.assertEqual(self.now(), {"task-2": "main"})

    def test_a_worktree_that_is_no_lane_has_the_same_plan(self):
        self.plan(("a.x", "none"), ("b.x", "none"), ("c.x", "none"))
        self.sh("mv ../plan.md . && git add plan.md && git commit -qm plan && git worktree add -q -b integ ../integ")
        self.sh('bash "$LANE" new --plan plan.md integ task-1', cwd=self.top + "/integ")
        self.sh('bash "$LANE" new --plan plan.md main task-2')
        self.assertEqual(self.now().keys(), {"task-3"})
        self.sh("git worktree add -q -b inside 'in/c++ (x)'")                             # in the checkout itself, and its name is no pattern
        self.sh('bash "$LANE" new --plan plan.md inside task-3', cwd=self.repo + "/in/c++ (x)")
        self.assertEqual(self.now(), {})
        self.assertIn("nothing in the plans can start now", self.sh('bash "$LANE" status'))

    def test_the_same_plan_by_any_path_and_a_plan_that_is_not_there(self):
        self.plan(("a.x", "none"), ("b.x", "none"))
        os.symlink(self.repo, self.top + "/link")
        self.sh("mkdir plans && mv ../plan.md plans/ && git add plans")
        self.dev({"check": "true", "plans": "./plans/plan.md"})
        integ, = self.new("main integ")
        self.sh('bash "$LANE" new --plan plans/plan.md main task-1', cwd=integ["worktree"])
        self.assertEqual(self.now().keys(), {"task-2"})
        self.dev({"check": "true", "plans": self.top + "/link/plans/plan.md nosuch.md"})   # no spaces in it
        out = self.sh('bash "$LANE" status')
        self.assertEqual(self.beside(out).keys(), {"task-2"})
        self.assertRegex(out, r'(?m)^"plans" in dev.json: no file .*/nosuch\.md$')
        self.sh("echo x > '%s/places'" % self.lanes(integ))
        self.assertIn("\n算不出現在能開哪一段", self.sh('bash "$LANE" status'))

    def test_plans_whose_names_have_no_letters_for_a_lane(self):
        for name in ("登入", "報表"):
            self.plan(("%s.x" % name, "none"), name=name)
        self.sh("mv ../登入.md ../報表.md . && git add .")
        self.dev({"check": "true", "plans": "登入.md 報表.md"})
        out = self.sh('bash "$LANE" status')
        self.assertEqual(self.beside(out).keys(), {"p1-task-1", "p2-task-1"})
        for command in re.findall(r"(?m)^    (\S+/lane\.sh new .*)$", out):
            self.sh(command)
        self.assertEqual(self.now(), {})
        self.sh("git mv 登入.md 登入-api.md && git mv 報表.md 報表-api.md && rm -r '%s'/p?-task-1/plan" % re.search(r"saved to (.*)/status\.md", out).group(1))
        self.dev({"check": "true", "plans": "登入-api.md 報表-api.md"})
        self.assertEqual(len(self.now()), 2)                                             # -api twice

    def test_a_group_does_not_start_beside_work_on_the_same_file(self):
        plan = self.plan(("a.x", "none"), ("圖.x", "none"), ("c.x", "none"), ("c.x", "none"), ("e.x", "- 等：x: 你的決定".lstrip("- ")), ("", "none"))
        a, = self.new("--plan %s main task-1" % plan)
        for do in ("echo x > 圖.x", "git add 圖.x", "git commit -qm work"):               # new, not committed, committed
            self.sh(do, cwd=a["worktree"])
            self.assertEqual(self.now().keys(), {"task-3-4"}, do)
        out = self.sh("rm %s/plan; bash \"$LANE\" new --plan %s main task-3 > /dev/null; bash \"$LANE\" status" % (os.path.dirname(a["report"]), plan))
        self.assertEqual(self.beside(out).keys(), {"task-1"})                            # 4 changes the file of 3, which has not written it yet
        self.assertIn("  Task 2: changes a file that task-1 changes\n", self.sh('bash "$LANE" status; echo 0 > "%s/places"; bash "$LANE" status' % self.lanes(a)))

    def test_places(self):
        plan = self.plan(*[("f%d.x" % n, "none") for n in range(1, 9)])
        self.dev({"check": "true", "lanes": "3"})
        a, b = self.new("--plan %s main task-1 task-2" % plan)
        self.assertEqual(self.now(), {"task-3": "main"})
        with open(os.path.dirname(a["report"]) + "/waiting", "w", encoding="utf-8") as f:
            f.write("要不要改設計\n")                                                       # it waits for the user: no place
        out = self.sh('bash "$LANE" status')
        self.assertRegex(out, r"(?m)^task-1 .* waits for the user: 要不要改設計 \(answered: rm .*/task-1/waiting\)")
        self.assertEqual(self.beside(out).keys(), {"task-3", "task-4"})
        self.work(b, "f2.x")
        self.says_review(b, (0, 1))
        self.assertEqual(len(self.now()), 2)                                             # something to mend: still at work
        self.says_review(b, (0, 0))
        self.assertEqual(len(self.now()), 3)                                             # it only waits for the merge
        self.sh(": > '%s/high'" % os.path.dirname(b["report"]))
        self.assertEqual(len(self.now()), 2)                                             # high risk, and no line 放錯
        for planted, n in (("放錯 1/1", 2), ("\n放錯 3/3", 2), ("放錯 3/3", 3)):             # too few; not in line 4
            self.says_review(b, (0, 0))
            self.sh("echo '%s' >> '%s/review-%s.md'" % (planted, os.path.dirname(b["report"]), self.at("task-2")))
            self.assertEqual(len(self.now()), n, planted)
        self.sh("rm '%s/high'" % os.path.dirname(b["report"]))
        self.new("main other")
        self.assertEqual(len(self.now()), 2)                                             # one outside the plans has one too
        with open(self.lanes(a) + "/places", "w") as f:
            f.write("1\n")
        out = self.sh('bash "$LANE" status')
        self.assertEqual(self.beside(out), {})
        self.assertIn("  Task 3: waits for a free place\n", out)

    def test_two_plans_with_the_same_numbers(self):
        p, q = self.plan(("a.x", "none"), ("b.x", "Task 1"), name="x-06-api"), self.plan(("c.x", "none"), ("d.x", "api#2"), name="x-07-web")
        self.sh("mkdir plans && mv ../x-0*.md plans/ && git add plans")
        self.dev({"check": "true", "plans": "plans/x-07-web.md plans/x-06-api.md"})
        self.assertEqual(self.now(), {"07-web-task-1": "main", "06-api-task-1-2": "main"})
        a, = self.new("--plan plans/x-06-api.md main 06-api-task-1-2")
        self.assertEqual(self.now(), {"07-web-task-1": "main"})                          # its Task 1 is not the one of the lane
        self.work(a, "a.x")
        out = self.sh('bash "$LANE" review 06-api-task-1-2')
        self.assertEqual(self.beside(out), {"07-web-task-1": "main", "07-web-task-2": self.at("06-api-task-1-2")})
        self.sh(re.search(r"(?m)^    (.* 07-web-task-2)$", out).group(1))
        self.quiet()

    def test_a_group_on_two_lanes_that_are_not_in_waits_for_one_to_go_in(self):
        a, b = self.new("--plan %s main task-1 task-2" % self.plan(("a.x", "none"), ("b.x", "none"), ("c.x", "Task 1, Task 2")))
        for lane, name in ((a, "a.x"), (b, "b.x")):
            self.work(lane, name)
            self.says_review(lane, (0, 0))
        self.assertEqual(self.now(), {})
        self.assertIn("  Task 3: waits until one of these is merged: task-1, task-2\n", self.sh('bash "$LANE" status'))

    def test_without_any_plan_nothing_is_said(self):
        self.new("main a")
        self.assertNotRegex(self.sh('bash "$LANE" status'), "can start now")

    def test_a_lane_whose_name_names_no_task_is_told(self):
        self.new("--plan %s main api" % self.plan(("a.x", "none")))
        self.assertIn("\n  lanes whose task is not known: api (", self.sh('bash "$LANE" status'))

    def test_the_third_round_is_the_last(self):
        self.dev({"check": "true"})
        a, = self.new("main a")
        for n, line in enumerate((None, None, "3, the last one: ", "more than 3: only with an answer of the user")):
            self.work(a, "f%d" % n)
            out = self.sh('bash "$LANE" review a')
            self.assertEqual("  round:  " in out, bool(line), out)
            self.assertIn("  round:    " + line if line else "review lane a", out)
            self.says_review(a, (1, 0))
            self.assertEqual("after 3 rounds: ask the user" in self.sh('bash "$LANE" status'), n >= 2)
        self.quiet()

    def test_a_hint_that_fails_says_nothing_and_stops_nothing(self):
        self.dev({"check": "true"})
        for n, spoil in enumerate(("rm plan.md", "echo hello > plan.md", "printf '### Task 1: a\\n### Task 1: b\\n' > plan.md", "for d in lanes/*/; do echo x > $d/places; done", "rm lanes/*/task-1/plan")):
            a, = self.new("--plan %s main task-1" % self.plan(("f.x", "none"), ("g.x", "none")))
            self.work(a, "f%d" % n)
            self.sh(spoil, cwd=self.top)
            out = self.sh('bash "$LANE" review task-1')
            self.assertIn("\nSend the review now", out, spoil)
            self.reviewed(a, name="lane-task-1")
            out += self.sh('bash "$LANE" merge task-1')
            self.assertIn("\nmerged task-1 into main ", out, spoil)
            self.assertNotRegex(out, r"can start now, in this order|Traceback|rror|Needs", spoil)   # merge says "can start now: " when it has to wait
            self.sh('bash "$LANE" rm task-1')

    def test_the_check_has_its_own_folder_and_process_group_and_none_of_our_locks(self):
        a, b = self.two("{ pwd; echo $TMPDIR; echo $LANE_MAIN; echo $CI ${BG_DIR:-none}; cat; ps -o pgid= -p $$; echo $PPID; "
                        "for n in 6 7 8 9; do ! { : >&$n; } 2> /dev/null || echo open $n; done; } > $OUT/env; "
                        "mkdir ro; touch ro/x $OUT/store; ln $OUT/store ro/linked 2> /dev/null; chmod 400 $OUT/store; chmod 555 ro")
        for hook in ("post-checkout", "post-merge"):                            # what git starts can stay in the background (gc): it has none either
            with open(self.repo + "/.git/hooks/" + hook, "w") as f:
                f.write("#!/usr/bin/env bash\nfor n in 6 7 8 9; do ! { : >&$n; } 2> /dev/null || echo open $n; done >> '%s/out/%s'\n" % (self.top, hook))
            os.chmod(self.repo + "/.git/hooks/" + hook, 0o755)
        self.sh('BG_DIR=/nowhere bash "$LANE" merge a')
        self.assertEqual(self.out("post-checkout") + self.out("post-merge"), "")
        work, tmp, main, ci, group, parent = self.out("env").splitlines()
        self.assertRegex(work, r"^%s/check\.\d+/work$" % re.escape(self.lanes(a)))
        self.assertEqual((tmp, main, ci), (work[:-4] + "tmp", self.repo, "1 none"))
        self.assertEqual(group.strip(), parent)                                # what end_job ends, and only the check is in it
        self.nothing_left(a, b)                                                # the read-only folder is gone too
        self.assertEqual(os.stat(self.top + "/out/store").st_mode & 0o777, 0o400)   # a hard link: its file keeps its mode

    def test_a_failed_setup_is_a_failed_check_and_setup_can_copy_from_the_main_checkout(self):
        self.dev({"lane_setup": "test ! -e '%s/bad' && cp -r \"$LANE_MAIN/node_modules\" ." % self.top, "check": "test -f node_modules/x/i.js"})
        a, = self.new("main a")
        self.assertTrue(os.path.isfile(a["worktree"] + "/node_modules/x/i.js"))
        self.work(a)
        self.reviewed(a)
        open(self.top + "/bad", "w").close()
        out = self.sh('bash "$LANE" merge a', 1)
        self.assertIn("    lane.sh: lane_setup in dev.json failed: test ! -e ", out)
        self.assertIn("nothing merged", out)
        self.nothing_left(a)
        os.remove(self.top + "/bad")
        self.sh('bash "$LANE" merge a')

    def test_main_moves_while_the_check_runs(self):
        a, b = self.two(self.GATE)
        m = self.start("merge a")
        self.until(lambda: self.runs() == ["start"], "the check")
        self.sh("git commit -q --allow-empty -m 'by hand'")
        self.until(lambda: self.runs() == ["start", "start"], "it begins again on the new tip")
        self.go()
        self.ends(m)
        self.assertIn("\nmain moved: once more, on its new tip\n", self.read(self.logs(a)[0]))
        self.assertEqual(self.runs(), ["start", "start", "end"])
        self.assertEqual(self.sh("git log --first-parent --format=%s -2").splitlines(), ["Merge lane-a", "by hand"])
        self.dev({"check": "echo start >> '%s/out/runs'; sleep 60" % self.top})
        m = self.start("merge b")
        self.until(lambda: self.runs()[-1] == "start", "the check")
        run = self.below(int(self.read(self.logs(b)[0][:-4] + ".pid")))[1]
        os.kill(run, signal.SIGSTOP)                                           # so that the merge has to count for itself
        try:
            self.until(lambda: self.sh("git commit -q --allow-empty -m again") or m.poll() is not None, "the merge stops", 20)
        finally:
            os.kill(run, signal.SIGCONT)
        self.assertIn("main moved 3 times while the check ran, nothing merged", self.ends(m, 1))
        self.dev({"check": "git -C \"$LANE_MAIN\" commit -q --allow-empty -m again; sleep 60"})   # one that commits there itself would never end
        out = self.sh('bash "$LANE" merge b', 1)
        self.assertIn("main moved 3 times while the check ran, nothing merged. Commit nothing on it until this is in: lane.sh merge b\n", out)
        self.nothing_left(a, b)
        self.assertEqual(self.last(b), "no result: main moved 3 times while this ran")
        self.assertNotIn("lane-b", self.sh("git branch --merged main"))

    def test_what_changes_while_the_check_runs_stops_the_merge(self):
        a, b = self.two("true")
        for do, said in (("echo fixed > f", "lane_setup or the check changed the files or the commit it checked"),
                         ("git commit -q --allow-empty -m late", "lane_setup or the check changed the files or the commit it checked"),
                         ("git -C \"$LANE_MAIN\" switch -q -c other1", "main moved, or another branch was checked out here"),
                         ("printf '擋合併 1\\n應修 0\\n小問題 0\\n' > $B/review-*.md", "has 擋合併 1"),
                         ("git -C $B/tree commit -q --allow-empty -m late; sleep 60", "lane b: a commit came in after"),      # said at once
                         ("rm -r $B", "or the lane is gone")):
            with self.subTest(do):
                self.reviewed(b, name="lane-b")
                self.dev({"check": "B='%s'; %s" % (os.path.dirname(b["report"]), do)})
                before = self.head()
                out = self.sh('bash "$LANE" merge b a', 1)
                self.assertIn(said, out)
                self.assertEqual(self.sh("git rev-parse main").strip(), before)
                self.assertEqual(self.head(), before)
                self.assertFalse(os.path.exists(self.lanes(a) + "/merges.log"))
                self.sh("git switch -q main")
                self.nothing_left(a)

    def test_a_file_in_the_way_stops_the_merge_and_the_pass_still_counts(self):
        a, b = self.two("echo start >> $OUT/runs")
        if os.geteuid() != 0:                                                  # root writes there anyway
            os.chmod(os.path.dirname(a["report"]), 0o500)
            self.assertIn("the check could not be started, nothing merged", self.sh('bash "$LANE" merge a', 1))
            os.chmod(os.path.dirname(a["report"]), 0o700)
        self.sh("echo mine > f")                                               # not in git here, and lane a adds one
        self.assertIn("main could not move to the merged result, nothing merged: lane.sh merge a\n", self.sh('bash "$LANE" merge a', 1))
        self.assertEqual(self.read(self.repo + "/f"), "mine\n")
        self.assertFalse(os.path.exists(self.lanes(a) + "/merges.log"))
        os.remove(self.repo + "/f")
        self.sh('bash "$LANE" merge a')
        self.assertEqual(self.runs(), ["start"])

    def test_a_stop_while_main_moves_does_not_lose_the_record(self):
        a, b = self.two("while [ ! -e $OUT/pid ]; do sleep 0.02; done")
        self.work(a, "more")
        with open(self.repo + "/.git/hooks/post-merge", "w") as f:                # git runs it when main has moved: everything of the merge gets a TERM
            f.write("#!/usr/bin/env bash\n[ \"$(git symbolic-ref -q --short HEAD)\" != main ] || kill -TERM -- \"-$(cat '%s/out/pid')\"\n" % self.top)
        os.chmod(self.repo + "/.git/hooks/post-merge", 0o755)
        m = self.start("merge --no-review read a")
        with open(self.top + "/out/pid.new", "w") as f:
            f.write(str(m.pid))
        os.rename(self.top + "/out/pid.new", self.top + "/out/pid")
        self.assertIn("\nmerged a into main (", self.ends(m, 143))
        self.assertIn(" %s a " % self.head(), self.read(self.lanes(a) + "/merges.log"))
        self.assertIn(" into main without review: read\n", self.read(self.lanes(a) + "/unreviewed.log"))
        out = self.sh('bash "$LANE" status')
        self.assertRegex(out, r"(?m)^a .*merged: lane\.sh rm a$")
        self.assertNotIn("merged by hand", out)
        self.nothing_left(a, b)

    def test_a_folder_that_cannot_be_removed_is_told_and_harms_nothing(self):
        a, b = self.two("true")
        os.makedirs(self.top + "/bin", exist_ok=True)
        with open(self.top + "/bin/rm", "w") as f:                               # as when a container left files of another user there
            f.write("#!/bin/sh\ncase \"$*\" in */check.*) exit 1 ;; esac\nexec /bin/rm \"$@\"\n")
        os.chmod(self.top + "/bin/rm", 0o755)
        self.assertIn("merged a into main", self.sh('PATH="%s/bin:$PATH" bash "$LANE" merge a' % self.top))
        left, = glob.glob(self.lanes(a) + "/check.[0-9]*")
        self.assertRegex(self.last(a), r"^passed: a merged into main, in 0:\d\d\. And could not remove all of %s \(.*\): remove it by hand$" % re.escape(left))

    def test_a_lane_on_work_that_is_not_in_yet_waits_for_it(self):
        a, b = self.two("true")
        self.sh("git checkout -q -b other && git commit -q --allow-empty -m other && git checkout -q main")
        c, = self.new("lane-a c")
        d, = self.new("other d")
        for lane, name in ((c, "h"), (d, "i")):
            self.work(lane, name)
            self.reviewed(lane, name=lane["branch"])
        before, of_a, of_d = self.head(), self.sh("git rev-parse lane-a")[:12], self.sh("git rev-parse other")[:12]
        for args in ("c", "c a"):                                              # with it, but after it, is too late
            out = self.sh('bash "$LANE" merge ' + args, 1)
            self.assertIn("lane c starts from %s, which is not in main yet: " % of_a, out)
            self.assertIn("It is from lane a: that one first, or both in one go, in this order: lane.sh merge a c\n", out)
        out = self.sh('bash "$LANE" merge d', 1)
        self.assertIn("It is in no lane: ", out)
        self.assertIn("take the lane's own commits over: git cherry-pick %s..lane-d\n" % of_d, out)
        self.assertEqual(self.head(), before)
        self.sh('bash "$LANE" merge a c')
        self.assertIn("lane-c", self.sh("git branch --merged main"))

    def test_a_lane_that_only_collects_needs_no_review_of_its_own(self):
        a, b = self.two(self.GATE)
        i, = self.new("main int")
        for n in "ab":
            out = self.sh('bash "$LANE" merge --no-check unused ' + n, cwd=i["worktree"])   # nobody waits here: the check comes with the lane
            self.assertRegex(out, r"(?m)^merged %s into lane-int \(\w{9}\)$" % n)
            self.assertIn("With all lanes in: cd %s && lane.sh merge int\n" % self.repo.replace(" ", "\\ "), out)
        self.assertNotIn("unused", self.read(self.lanes(a) + "/unreviewed.log"))
        self.assertRegex(self.sh('bash "$LANE" status'), r"(?m)^int .* collects a b, each reviewed: lane\.sh merge int$")
        self.go()
        out = self.sh('bash "$LANE" merge int')
        self.assertIn("lane int: only collects a b, each let in by its own review\n", out)
        self.assertEqual(self.runs().count("end"), 1)                          # the one that was started for it
        self.assertIn("lane-b", self.sh("git branch --merged main"))
        c, j = self.new("main c j")
        self.work(c, "h")
        self.reviewed(c, name="lane-c")
        self.sh('bash "$LANE" merge c', cwd=j["worktree"])
        high = os.path.dirname(j["report"]) + "/high"
        open(high, "w").close()
        self.assertIn("lane j: ", self.sh('bash "$LANE" merge j', 1))
        os.remove(high)
        self.work(j, "own")                                                    # a commit that nobody has seen
        self.assertRegex(self.sh('bash "$LANE" merge j', 1), r"lane j: \w{12} has no review")
        self.assertNotIn("lane-c", self.sh("git branch --merged main"))

    def test_review_and_merge_from_other_folders(self):
        a, b = self.two("echo start >> $OUT/runs")
        i, = self.new("main int")
        self.fix(a)
        self.assertIn("the whole check does not run now", self.sh('bash "$LANE" review a', cwd=i["worktree"]))   # into a lane: checked with that
        self.assertEqual(self.logs(a), [])
        self.assertIn("runs beside this review", self.sh('bash "$LANE" review a', cwd=a["worktree"]))           # in the lane itself: into main
        self.quiet()
        self.assertRegex(self.last(a), "^passed: a merged into main")
        self.reviewed(a)
        self.assertIn("this is lane a itself. Run it in the checkout it goes into: cd %s && lane.sh merge a\n" % self.repo.replace(" ", "\\ "),
                      self.sh('bash "$LANE" merge a', 1, a["worktree"]))
        self.sh("git checkout -q --detach")
        self.assertIn("not on a branch", self.sh('bash "$LANE" merge a', 1))
        self.sh("git checkout -q main")
        self.sh('bash "$LANE" merge a')
        self.assertEqual(self.runs(), ["start"])

    def test_a_folder_that_new_did_not_make_stops_nothing(self):
        a, = self.new("main a")
        os.makedirs(self.lanes(a) + "/odd/tree")
        out = self.sh('bash "$LANE" status')
        self.assertIn("\nodd: not made by lane.sh new (no file base, or no branch lane-odd), left out\n", out)
        self.assertRegex(out, "(?m)^a ")
        for what in ("review odd", "merge --no-review t odd"):
            self.assertIn("lane odd was not made by lane.sh new", self.sh('bash "$LANE" ' + what, 1))

    def test_what_an_older_lane_sh_left_is_in_nobodys_way(self):
        a, b = self.two("true")
        root = self.lanes(a)
        self.sh("mkdir '%s/merge.lock' && git worktree add -q --detach '%s/merge.lock/work'" % (root, root))
        for name, text in (("merges.log", "2026-01-01T00:00:00Z failed 3s a b\n2026-01-01T00:00:00Z flaky /x/check-1-once.log a\n"),
                           ("plans.log", "0123 /x/plan.md\n"), ("check-0123456789ab.log", "old output\n")):
            with open(root + "/" + name, "w") as f:
                f.write(text)
        self.fix(a)
        self.sh('bash "$LANE" review a')
        self.reviewed(a)
        self.sh('bash "$LANE" merge a')
        out = self.sh('bash "$LANE" status')
        self.assertRegex(out, r"(?m)^a .*merged: lane\.sh rm a\n    check: passed: a merged into main")
        self.assertNotIn("merged by hand", out)
        self.assertIn("removed a ", self.sh('bash "$LANE" rm a'))

    def test_rm_names_merges_by_hand(self):
        a, b = self.new("main a b")
        self.work(a)
        self.sh("git merge -q --ff-only lane-a")                                # only seen while the branch is there
        out = self.sh('bash "$LANE" rm a')
        self.assertIn("removed a ", out)
        self.assertIn("lane-a fast-forward", out.split("merged by hand", 1)[1])
        self.assertNotIn("merged by hand", self.sh('bash "$LANE" rm b'))

    def test_the_block_says_what_the_agent_does_not_run_itself(self):
        with open(self.top + "/plan.md", "w") as f:
            f.write("# Plan\n\n## 驗收題目\n\n1. q\n")
        out = self.sh('bash "$LANE" new --plan ../plan.md main a')
        self.assertRegex(out, r"(?m)^  waiting:  .*No command of over 5 minutes, not the whole check, not the full smoke test \(unless the brief is to change it\)")
        self.assertRegex(out, r"(?m)^  done: .*what only the whole program running can show: name the step of the check that does, do not start it yourself$")
        self.assertNotRegex(out, r"(?m)^  mutate:")                            # the word can be in the path of the copy these tests run in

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

    def test_new_removes_lanes_merged_over_a_day_ago(self):
        names = "gone recent dirty more busy open".split()
        lanes = dict(zip(names, self.new("main " + " ".join(names))))
        root = self.lanes(lanes["gone"])
        for n in names:
            self.work(lanes[n], n)
        for n in names[:-1]:
            self.sh("git merge -q --no-edit lane-" + n)
        with open(root + "/merges.log", "w") as f:
            for n in names[:-1]:
                when = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - (3600 if n == "recent" else 90000)))
                f.write("%s %s %s %s 5s -\n" % (when, "0" * 40, n, self.sh("git rev-parse lane-" + n).strip()[:12]))
        with open(lanes["dirty"]["worktree"] + "/new.txt", "w") as f:
            f.write("not committed")
        self.work(lanes["more"], "later")                                       # a commit after the merge
        p = subprocess.Popen(["sleep", "60"], cwd=lanes["busy"]["worktree"])
        self.addCleanup(lambda: (p.kill(), p.wait()))
        r = subprocess.run(["bash", LANE, "new", "--no-plan", "t", "main", "next"], cwd=self.repo, env={**ENV, **self.env},
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("removed", r.stdout)                                    # that is pasted into a brief
        self.assertIn("removed gone (reports in ", r.stderr)
        self.assertIn("kept dirty: uncommitted work", r.stderr)
        busy = ["busy"] if os.path.isdir("/proc/self") else []
        self.assertEqual([n for n in names if os.path.isdir(lanes[n]["worktree"])], ["recent", "dirty", "more"] + busy + ["open"])
        self.assertEqual([a[:5] for a in self.archived(root) if a.startswith("gone")], ["gone-"])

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
