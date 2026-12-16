#!/usr/bin/env python3
"""python3 test_dispatch_guard.py: the hook as Claude Code calls it before the main conversation (or the lead agent)
starts an agent."""
import json, os, subprocess, sys, tempfile, time, unittest
os.environ["LEAN_DEV_FLOW_LOG"] = "off"   # the hooks run by these tests do not count as real use

HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dispatch_guard.py")
BLOCK = "lane a\n  worktree: /x/a/tree\n  branch:   lane-a\n  report:   /x/a/report.md (write the hand-back here as well)\n"
REVIEW_PLAN = "review plan p (read only: change nothing)\n  plan:     /x/plan.md\n  report:   /x/plan-review-p/review.md\n"
RETRO = "retro (read only: write nothing but the report)\n  facts:    /x/retro/facts.md\n  previous: none\n  report:   /x/retro/root-cause-20261216-1200.md\n"


def reply(n, **more):
    return json.dumps({"type": "assistant", "message": {"usage": {"input_tokens": 2, "cache_read_input_tokens": n - 2}}, **more})


class Dispatch(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = d.name
        self.config = os.path.join(self.dir, "config")
        self.plugin = os.path.join(self.dir, "plugin")
        os.makedirs(os.path.join(self.config, "plugins"))
        os.makedirs(os.path.join(self.plugin, ".claude-plugin"))
        self.json(os.path.join(self.plugin, ".claude-plugin", "plugin.json"), {"name": "lean-dev-flow", "version": "1.16.0"})
        self.installed("1.16.0")
        self.log = os.path.join(self.dir, "t.jsonl")
        self.size(20_000)

    def json(self, path, data):
        with open(path, "w") as f:
            json.dump(data, f)

    def installed(self, version):
        self.json(os.path.join(self.config, "plugins", "installed_plugins.json"),
                  {"plugins": {"lean-dev-flow@someone": [{"version": version, "installPath": os.path.join(self.dir, "cache", version)}]}})

    def usage(self, five, seven=10, reset=3600):
        self.json(os.path.join(self.config, "lean-dev-flow-usage.json"),
                  {"five_hour": {"used_percentage": five, "resets_at": time.time() + reset},
                   "seven_day": {"used_percentage": seven, "resets_at": time.time() + 86400}})

    def size(self, n, path=None, **more):
        with open(path or self.log, "w") as f:
            f.write(reply(n, **more) + "\n")

    def call(self, kind="lean-dev-flow:implementer", prompt=BLOCK, stdin=None, env=None, **more):
        stdin = stdin if stdin is not None else json.dumps({
            "session_id": "s1", "transcript_path": self.log, "tool_name": "Agent",
            "tool_input": {"subagent_type": kind, "prompt": prompt, "description": "x"}, **more})
        r = subprocess.run([sys.executable, HOOK], input=stdin, capture_output=True, text=True, env={
            **os.environ, "TMPDIR": self.dir, "CLAUDE_CONFIG_DIR": self.config, "CLAUDE_PLUGIN_ROOT": self.plugin,
            "LEAN_DEV_FLOW_DISPATCH": "", "LEAN_DEV_FLOW_USAGE": "", "LEAN_DEV_FLOW_CONTEXT_STOP": "", "CLAUDE_PROJECT_DIR": "",
            **(env or {})})
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        if not r.stdout:
            return None, ""
        out = json.loads(r.stdout)["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], "PreToolUse")
        if "permissionDecision" in out:
            self.assertEqual(out["permissionDecision"], "deny")
            return "deny", out["permissionDecisionReason"]
        return "say", out["additionalContext"]

    def test_quiet_when_all_is_well(self):
        self.usage(40)
        self.assertEqual(self.call(), (None, ""))
        self.assertEqual(self.call("general-purpose", prompt="look"), (None, ""))

    def test_brief_without_the_lane_block(self):
        what, said = self.call(prompt="去做 Task 3")
        self.assertEqual(what, "deny")
        self.assertIn("lane.sh new", said)
        self.assertEqual(self.call("lean-dev-flow:reviewer", prompt="審 lane a")[0], "deny")
        self.assertEqual(self.call("Explore", prompt="look"), (None, ""))       # not ours

    def test_usage(self):
        self.usage(95)
        what, said = self.call()
        self.assertEqual(what, "deny")
        self.assertIn("95%", said)
        self.assertEqual(self.call("general-purpose", prompt="build it\n" + BLOCK)[0], "deny")
        what, said = self.call("lean-dev-flow:reviewer")                         # finishes paid work: only told
        self.assertEqual(what, "say")
        self.assertEqual(self.call("lean-dev-flow:fixer"), (None, ""))           # told once
        self.assertEqual(self.call("general-purpose", prompt="build it"), (None, ""))  # no lane: it writes no code here
        self.usage(10, seven=92)
        self.assertEqual(self.call()[0], "deny")

    def test_usage_warning_once(self):
        self.usage(80)
        what, said = self.call()
        self.assertEqual(what, "say")
        self.assertIn("80%", said)
        self.assertEqual(self.call(), (None, ""))

    def test_usage_numbers_can_be_set(self):
        self.usage(60)
        self.assertEqual(self.call(env={"LEAN_DEV_FLOW_USAGE": "50,60"})[0], "deny")

    def test_old_or_missing_usage_is_silence(self):
        self.usage(99, reset=-10)
        self.assertEqual(self.call(), (None, ""))
        os.remove(os.path.join(self.config, "lean-dev-flow-usage.json"))
        self.assertEqual(self.call(), (None, ""))
        with open(os.path.join(self.config, "lean-dev-flow-usage.json"), "w") as f:
            f.write("{bad")
        self.assertEqual(self.call(), (None, ""))

    def test_context(self):
        self.size(310_000)
        what, said = self.call()
        self.assertEqual(what, "deny")
        self.assertIn("310k", said)
        self.assertIn("lane.sh status", said)
        self.assertEqual(self.call("lean-dev-flow:reviewer"), (None, ""))
        self.assertEqual(self.call("lean-dev-flow:fixer"), (None, ""))
        self.assertEqual(self.call(env={"LEAN_DEV_FLOW_CONTEXT_STOP": "400000"}), (None, ""))

    def test_who_counts_as_a_builder(self):
        self.size(310_000)
        for kind, prompt in (("lean-dev-flow:implementer", BLOCK), ("lean-dev-flow:lead", BLOCK), ("general-purpose", BLOCK),
                             ("", "do it\n" + BLOCK), ("Explore", "  branch:\tlane-x\n")):
            self.assertEqual(self.call(kind, prompt=prompt)[0], "deny", (kind, prompt))
        for kind, prompt in (("lean-dev-flow:retro", RETRO), ("general-purpose", "read docs/x.md and sum it up"),
                             ("Explore", "find where branch names are made"), ("general-purpose", "branch: main\n"),
                             ("lean-dev-flow:reviewer", BLOCK), ("lean-dev-flow:fixer", BLOCK), ("lean-dev-flow:reviewer", REVIEW_PLAN)):
            self.assertEqual(self.call(kind, prompt=prompt), (None, ""), (kind, prompt))

    def test_blocks_of_review_plan_and_retro_pass_the_brief_check(self):
        for kind, prompt in (("lean-dev-flow:reviewer", REVIEW_PLAN), ("lean-dev-flow:retro", RETRO)):
            self.assertEqual(self.call(kind, prompt=prompt), (None, ""), kind)
        self.assertEqual(self.call("lean-dev-flow:retro", prompt="回顧這次交付")[0], "deny")

    def test_the_lead_is_checked_like_the_coordinator_with_its_own_transcript(self):
        own = os.path.join(self.dir, "t", "subagents", "agent-a1.jsonl")
        os.makedirs(os.path.dirname(own))
        self.size(20_000)                                    # the main conversation is small
        self.size(310_000, own, isSidechain=True)             # the lead's own transcript is not
        what, said = self.call(agent_id="a1", agent_type="lean-dev-flow:lead")
        self.assertEqual(what, "deny")
        self.assertIn("310k", said)
        self.assertEqual(self.call(agent_id="a1", agent_type="lean-dev-flow:lead", prompt="去做 Task 3")[0], "deny")
        self.size(20_000, own, isSidechain=True)
        self.size(400_000)                                    # the main conversation's size is not the lead's
        self.assertEqual(self.call(agent_id="a1", agent_type="lean-dev-flow:lead"), (None, ""))
        os.remove(own)                                        # no transcript of its own: not refused for size
        self.assertEqual(self.call(agent_id="a1", agent_type="lean-dev-flow:lead"), (None, ""))
        self.size(310_000, own, isSidechain=True)
        self.assertEqual(self.call(agent_id="a1", agent_type="lean-dev-flow:lead", transcript_path=own)[0], "deny")
        self.assertEqual(self.call(agent_id="a1", agent_type="lean-dev-flow:implementer", prompt="去做"), (None, ""))
        self.assertEqual(self.call(agent_id="a1", prompt="去做"), (None, ""))

    def test_size_is_the_last_reply_of_the_main_conversation(self):
        sizes = (("main last", [reply(400_000), reply(20_000)], None), ("agent reply skipped", [reply(20_000), reply(400_000, isSidechain=True)], None),
                 ("zeros skipped", [reply(400_000), json.dumps({"type": "assistant", "message": {"usage": {"input_tokens": 0}}})], "deny"),
                 ("cut first line", ["x" * 3_000_000, reply(310_000), '{"type":"user"}'], "deny"))
        for name, lines, want in sizes:
            with open(self.log, "w") as f:
                f.write("\n".join(lines))
            self.assertEqual(self.call()[0], want, name)
        for lines in ((), ("",), ("not json \"usage\"",), ('["usage"]',), ('{"type":"assistant","message":"usage"}',),
                      ('{"type":"assistant","message":{"usage":"many"}}',), ('{"type":"assistant","message":{"usage":{"input_tokens":"9"}}}',)):
            with open(self.log, "w") as f:
                f.write("\n".join(lines))
            self.assertEqual(self.call(), (None, ""), lines)

    def test_version(self):
        self.installed("1.17.0")
        what, said = self.call()
        self.assertEqual(what, "say")
        self.assertIn("1.16.0", said)
        self.assertIn("1.17.0", said)
        self.assertEqual(self.call(), (None, ""))

    def test_version_is_the_newest_install_and_only_when_newer(self):
        install = lambda *vs: self.json(os.path.join(self.config, "plugins", "installed_plugins.json"), {"plugins": {
            "lean-dev-flow@someone": [{"version": v, "installPath": os.path.join(self.dir, "cache", v)} for v in vs]}})
        install("1.9.0", "1.17.0", "1.10.0")
        what, said = self.call()
        self.assertIn("1.17.0", said)
        self.assertNotIn("1.10.0", said)
        install("1.9.0")          # an older install elsewhere is not a newer version
        self.assertEqual(self.call(env={"TMPDIR": tempfile.mkdtemp(dir=self.dir)}), (None, ""))

    def test_version_counts_only_installs_that_apply_here(self):
        here, other = os.path.join(self.dir, "proj"), os.path.join(self.dir, "proj2")
        for d in (here, other):
            os.makedirs(d)
        self.json(os.path.join(self.config, "plugins", "installed_plugins.json"), {"plugins": {"lean-dev-flow@someone": [
            {"version": "1.18.0", "installPath": os.path.join(self.dir, "cache", "1.18.0"), "scope": "project", "projectPath": here}]}})
        self.assertEqual(self.call(cwd=other), (None, ""))     # a neighbour with the same start is not inside
        what, said = self.call(cwd=here)
        self.assertIn("1.18.0", said)

    def test_a_refusal_keeps_the_reminders(self):
        self.usage(80)
        self.installed("1.17.0")
        what, said = self.call(prompt="去做 Task 3")
        self.assertEqual(what, "deny")
        self.assertIn("lane.sh new", said)
        self.assertIn("80%", said)
        self.assertIn("1.17.0", said)
        self.assertEqual(self.call(), (None, ""))                                # both were said, so not again

    def test_only_the_main_conversation_and_the_lead(self):
        self.usage(99)
        self.assertEqual(self.call(agent_id="a1", agent_type="lean-dev-flow:implementer"), (None, ""))
        self.assertEqual(self.call(agent_id="a1", agent_type="general-purpose"), (None, ""))
        self.assertEqual(self.call(agent_id="a1", agent_type="lean-dev-flow:lead")[0], "deny")

    def repo(self, name, worktree=None):
        """A real git repository under the test folder; with worktree, also a linked worktree of it. Returns its folder."""
        top = os.path.join(self.dir, name)
        git = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True,
                                        env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")})
        git("init", "-q", top)
        git("-C", top, "commit", "-q", "--allow-empty", "-m", "init")
        if worktree:
            git("-C", top, "worktree", "add", "-q", "-b", "lane-" + name, os.path.join(self.dir, worktree))
        return top

    def lane(self, worktree):
        return "lane a\n  worktree: %s\n  branch:   lane-a\n  report:   /x/a/report.md (write the hand-back here as well)\n" % worktree

    def test_worktree_in_another_repo_is_said_once_per_repo(self):
        here, there, third = self.repo("here"), self.repo("there", worktree="there-tree"), self.repo("third", worktree="third-tree")
        what, said = self.call(prompt=self.lane(os.path.join(self.dir, "there-tree")), cwd=here)
        self.assertEqual(what, "say")
        self.assertIn("工作在另一個 repo", said)
        self.assertIn(os.path.realpath(os.path.join(there, ".git")), said)
        self.assertEqual(self.call(prompt=self.lane(os.path.join(self.dir, "there-tree")), cwd=here), (None, ""))   # once
        self.assertEqual(self.call(prompt=self.lane(there), cwd=here), (None, ""))       # same repo, main folder: still once
        self.assertEqual(self.call(prompt=self.lane(os.path.join(self.dir, "third-tree")), cwd=here)[0], "say")  # a new repo
        self.assertEqual(self.call(prompt=self.lane(there), cwd=here, session_id="s2")[0], "say")      # a new conversation

    def test_worktree_in_the_same_repo_is_silence(self):
        here = self.repo("here", worktree="here-tree")
        os.makedirs(os.path.join(here, "sub"))
        for cwd in (here, os.path.join(here, "sub"), os.path.join(self.dir, "here-tree")):
            self.assertEqual(self.call(prompt=self.lane(os.path.join(self.dir, "here-tree")), cwd=cwd), (None, ""), cwd)
        link = os.path.join(self.dir, "link")                                  # another path to the same repo
        os.symlink(here, link)
        self.assertEqual(self.call(prompt=self.lane(os.path.join(self.dir, "here-tree")), cwd=link), (None, ""))
        self.assertEqual(self.call(prompt=self.lane(here + "/"), cwd=here), (None, ""))

    def test_the_project_dir_comes_before_cwd(self):
        here, there = self.repo("here"), self.repo("there", worktree="there-tree")
        tree = os.path.join(self.dir, "there-tree")
        # the project is the other repo itself: cwd elsewhere does not matter
        self.assertEqual(self.call(prompt=self.lane(tree), cwd=here, env={"CLAUDE_PROJECT_DIR": there}), (None, ""))
        self.assertEqual(self.call(prompt=self.lane(tree), cwd=there, env={"CLAUDE_PROJECT_DIR": here})[0], "say")

    def test_git_variables_of_the_caller_do_not_decide_the_repo(self):
        here, there = self.repo("here"), self.repo("there", worktree="there-tree")
        # run from inside a git hook, GIT_DIR would make every folder look like the same repository
        what, said = self.call(prompt=self.lane(os.path.join(self.dir, "there-tree")), cwd=here,
                               env={"GIT_DIR": os.path.join(here, ".git"), "GIT_WORK_TREE": here})
        self.assertEqual(what, "say")

    def test_no_project_or_no_worktree_or_no_git_is_silence(self):
        here, there = self.repo("here"), self.repo("there", worktree="there-tree")
        tree = os.path.join(self.dir, "there-tree")
        plain = os.path.join(self.dir, "plain")                                # a folder outside any repository
        os.makedirs(plain)
        nogit = os.path.join(self.dir, "nogit")                                # PATH without git: git cannot run
        os.makedirs(nogit)
        for name, more, env in (("no cwd, no project dir", {}, None), ("cwd not a repo", {"cwd": plain}, None),
                                ("cwd missing", {"cwd": os.path.join(self.dir, "gone")}, None),
                                ("project dir not a repo", {"cwd": here}, {"CLAUDE_PROJECT_DIR": plain}),
                                ("git missing", {"cwd": here}, {"PATH": nogit})):
            self.assertEqual(self.call(prompt=self.lane(tree), env=env, **more), (None, ""), name)
        for worktree in (os.path.join(self.dir, "gone-tree"), plain):         # worktree missing, or not in a repo
            self.assertEqual(self.call(prompt=self.lane(worktree), cwd=here), (None, ""), worktree)
        self.assertEqual(self.call(prompt=BLOCK.replace("  worktree: /x/a/tree\n", ""), cwd=here), (None, ""))
        self.assertEqual(self.call(prompt=self.lane(tree), cwd=here)[0], "say")   # none of the above used up the one time

    def test_another_repo_changes_no_refusal_or_pass(self):
        here, there = self.repo("here"), self.repo("there", worktree="there-tree")
        tree = os.path.join(self.dir, "there-tree")
        self.size(310_000)
        what, said = self.call(prompt=self.lane(tree), cwd=here)               # still refused for size, and told
        self.assertEqual(what, "deny")
        self.assertIn("310k", said)
        self.assertIn("工作在另一個 repo", said)
        self.assertEqual(self.call("lean-dev-flow:reviewer", prompt=self.lane(tree), cwd=here), (None, ""))   # passes
        self.size(20_000)
        what, said = self.call(prompt="去做\n  worktree: %s\n" % tree, cwd=here, session_id="s3")   # no report: still refused
        self.assertEqual(what, "deny")
        self.assertIn("lane.sh new", said)

    def test_two_calls_at_once_say_it_once(self):
        here, there = self.repo("here"), self.repo("there", worktree="there-tree")
        stdin = json.dumps({"session_id": "s4", "transcript_path": self.log, "tool_name": "Agent", "cwd": here,
                            "tool_input": {"subagent_type": "lean-dev-flow:implementer", "prompt": self.lane(os.path.join(self.dir, "there-tree"))}})
        env = {**os.environ, "TMPDIR": self.dir, "CLAUDE_CONFIG_DIR": self.config, "CLAUDE_PLUGIN_ROOT": self.plugin,
               "LEAN_DEV_FLOW_DISPATCH": "", "LEAN_DEV_FLOW_USAGE": "", "LEAN_DEV_FLOW_CONTEXT_STOP": "", "CLAUDE_PROJECT_DIR": ""}
        for _ in range(5):
            procs = [subprocess.Popen([sys.executable, HOOK], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env)
                     for _ in range(8)]
            outs = [p.communicate(stdin)[0] for p in procs]
            self.assertEqual(sum("工作在另一個 repo" in o for o in outs), 1, outs)
            for name in os.listdir(self.dir):
                if name.startswith("lean-dev-flow-said-"):
                    os.remove(os.path.join(self.dir, name))

    def test_setting_and_anything_unexpected(self):
        self.usage(99)
        self.assertEqual(self.call(env={"LEAN_DEV_FLOW_DISPATCH": "off"}), (None, ""))
        for stdin in ("", "{", "[]", "{}", '{"tool_name":"Agent","tool_input":null}', '{"tool_name":"Bash"}'):
            self.call(stdin=stdin)
        self.assertEqual(self.call(env={"CLAUDE_PLUGIN_ROOT": os.path.join(self.dir, "nowhere")})[0], "deny")   # usage still counts


if __name__ == "__main__":
    unittest.main()
