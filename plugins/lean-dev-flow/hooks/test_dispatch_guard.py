#!/usr/bin/env python3
"""python3 test_dispatch_guard.py: the hook as Claude Code calls it before the main conversation starts an agent."""
import glob, json, os, subprocess, sys, tempfile, time, unittest
os.environ["LEAN_DEV_FLOW_LOG"] = "off"   # the hooks run by these tests do not count as real use

HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dispatch_guard.py")
BLOCK = "lane a\n  worktree: /x/a/tree\n  branch:   lane-a\n  report:   /x/a/report.md (write the hand-back here as well)\n"
REVIEW_PLAN = "review plan p (read only: change nothing)\n  plan:     /x/plan.md\n  report:   /x/plan-review-p/review.md\n"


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
        self.log = os.path.join(self.dir, "t.jsonl")
        self.size(20_000)
        os.makedirs(os.path.join(self.dir, "bin"))
        with open(os.path.join(self.dir, "bin", "claude"), "w") as f:     # prints what `claude -p /usage` prints
            f.write('#!/bin/sh\n[ "$*" = "-p /usage --setting-sources user --strict-mcp-config" ] || exit 9\n'
                    '[ "$(ls -ld . | cut -c1-10)" = drwx------ ] && [ -z "$(ls -A)" ] || exit 7\n[ "$LEAN_DEV_FLOW_DISPATCH" = off ] || exit 8\n'
                    'cat "$FAKE_USAGE" 2>/dev/null || exit 1\n[ -z "$FAKE_SLEEP" ] || sleep "$FAKE_SLEEP"\n')
        os.chmod(os.path.join(self.dir, "bin", "claude"), 0o755)
        self.usage(10)

    def json(self, path, data):
        with open(path, "w") as f:
            json.dump(data, f)

    def usage(self, five, seven=10):
        with open(os.path.join(self.dir, "usage.txt"), "w") as f:
            f.write("You are currently using your subscription\n\nCurrent session: %d%% used · 1h of 5h · resets 5:30am\n"
                    "Current week (all models): %d%% used · resets 3pm\nCurrent week (Fable): 99%% used\n" % (five, seven))

    def size(self, n):
        with open(self.log, "w") as f:
            f.write(reply(n) + "\n")

    def call(self, kind="lean-dev-flow:implementer", prompt=BLOCK, stdin=None, env=None, **more):
        stdin = stdin if stdin is not None else json.dumps({
            "session_id": "s1", "transcript_path": self.log, "tool_name": "Agent",
            "tool_input": {"subagent_type": kind, "prompt": prompt, "description": "x"}, **more})
        r = subprocess.run([sys.executable, HOOK], input=stdin, capture_output=True, text=True, env={
            **os.environ, "PATH": os.path.join(self.dir, "bin") + os.pathsep + os.environ["PATH"], "FAKE_USAGE": os.path.join(self.dir, "usage.txt"),
            "TMPDIR": self.dir, "CLAUDE_CONFIG_DIR": self.config, "CLAUDE_PLUGIN_ROOT": self.plugin,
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
        self.assertEqual(self.call("lean-dev-flow:reviewer"), (None, ""))        # writes no code: not even asked
        self.assertEqual(self.call("general-purpose", prompt="build it"), (None, ""))  # no lane: it writes no code here
        self.usage(10, seven=92)
        self.assertEqual(self.call()[0], "deny")
        self.usage(89, seven=89)                                                 # the Fable line (99%) is not read
        self.assertNotEqual(self.call()[0], "deny")

    def test_a_full_quota_follows_the_answer_in_the_plan(self):
        lane = os.path.join(self.dir, "lane")
        os.makedirs(lane + "/tree")
        brief = "lane x\n  worktree: %s/tree\n  branch:   lane-x\n  report:   %s/report.md\n" % (lane, lane)
        plan = os.path.join(self.dir, "計畫 1.md")
        with open(lane + "/plan", "w") as f:
            f.write(plan + "\n")
        def ask(line, used):
            with open(plan, "w") as f:
                f.write("# Plan\n\n%s\n\n### Task 1: x\n" % line)
            self.usage(used)
            return self.call(prompt=brief)
        self.assertEqual(ask("- 額度到上限：繼續", 95), (None, ""))
        what, said = ask("**額度到上限**：關鍵路徑（12-22 同意）", 95)
        self.assertEqual(what, "say")
        self.assertIn("longest chain", said)
        what, said = ask("- 額度到上限：等重置", 95)
        self.assertEqual(what, "deny")
        self.assertIn("不用再問", said)
        for line in ("", "- 額度到上限：", "- 額度到上限：繼續／關鍵路徑／等重置", "- 額度到上限：繼續或等重置", "- 額度到上限：看情況", "本計畫的額度到上限：繼續",
                     "```\n額度到上限：繼續\n```", "~~~\n額度到上限：繼續\n~~~", "- 額度到上限：繼續\n- 額度到上限：等重置"):   # no answer: as before
            what, said = ask(line, 95)
            self.assertEqual(what, "deny", line)
            self.assertIn("告訴使用者", said, line)
        for line in ("- 額度到上限：繼續", "- 額度到上限：關鍵路徑"):                # nothing left: an agent would only be cut off
            self.assertEqual(ask(line, 100)[0], "deny", line)
        self.assertEqual(ask("```\n額度到上限：繼續\n```\n- 額度到上限：等重置", 95)[0], "deny")
        self.assertEqual(ask("```\n額度到上限：等重置\n```\n- 額度到上限：繼續", 95), (None, ""))
        self.assertIn("照使用者選的「等重置」", ask("- 額度到上限：等重置", 80)[1])
        with open(plan, "wb") as f:
            f.write(b"\xff\xfe")                                                 # cannot be read: no answer
        self.usage(95)
        self.assertEqual(self.call(prompt=brief)[0], "deny")
        os.remove(plan)
        self.assertEqual(self.call(prompt=brief)[0], "deny")

    def test_usage_warning_once(self):
        self.usage(80)
        what, said = self.call()
        self.assertEqual(what, "say")
        self.assertIn("80%", said)
        self.assertEqual(self.call(), (None, ""))

    def test_usage_numbers_can_be_set(self):
        self.usage(60)
        self.assertEqual(self.call(env={"LEAN_DEV_FLOW_USAGE": "50,60"})[0], "deny")

    def test_no_answer_is_said_once(self):
        for name, env, text in (("fails", {"FAKE_USAGE": "/nonexistent"}, None), ("other text", {}, "Usage unavailable for API keys\n"),
                                ("one window", {}, "Current session: 99% used\n"), ("too slow", {"FAKE_SLEEP": "9"}, None)):
            if text is not None:
                with open(os.path.join(self.dir, "usage.txt"), "w") as f:
                    f.write(text)
            else:
                self.usage(99)
            for mark in glob.glob(os.path.join(self.dir, "lean-dev-flow-said-*")):
                os.remove(mark)
            t = time.time()
            what, said = self.call(env=env)
            self.assertLess(time.time() - t, 9.5, name)                          # inside the hook's 10 seconds
            self.assertEqual(what, "say", name)
            self.assertIn("讀不到額度", said)
            self.assertIn("不要請使用者貼", said)
            self.assertEqual(self.call(env=env), (None, ""), name)               # once
        self.assertEqual(self.call("lean-dev-flow:reviewer", env={"FAKE_USAGE": "/nonexistent"}), (None, ""))

    def test_context(self):
        self.size(310_000)
        what, said = self.call()
        self.assertEqual(what, "deny")
        self.assertIn("310k", said)
        self.assertIn("lane.sh status", said)
        self.assertEqual(self.call("lean-dev-flow:reviewer"), (None, ""))
        self.assertEqual(self.call(env={"LEAN_DEV_FLOW_CONTEXT_STOP": "400000"}), (None, ""))

    def test_a_fix_in_a_reviewed_lane_is_not_refused(self):
        self.size(310_000)
        lane = os.path.join(self.config, "lane [x]")
        os.makedirs(lane + "/tree")
        brief = "lane x\n  worktree: %s/tree\n  branch:   lane-x\n  report:   %s/report.md\n" % (lane, lane)
        self.assertEqual(self.call(prompt=brief)[0], "deny")
        open(lane + "/review-123456789abc.md", "w").close()
        self.assertNotEqual(self.call(prompt=brief)[0], "deny")

    def test_who_counts_as_a_builder(self):
        self.size(310_000)
        for kind, prompt in (("lean-dev-flow:implementer", BLOCK), ("general-purpose", BLOCK),
                             ("", "do it\n" + BLOCK), ("Explore", "  branch:\tlane-x\n")):
            self.assertEqual(self.call(kind, prompt=prompt)[0], "deny", (kind, prompt))
        for kind, prompt in (("general-purpose", "read docs/x.md and sum it up"),
                             ("Explore", "find where branch names are made"), ("general-purpose", "branch: main\n"),
                             ("lean-dev-flow:reviewer", BLOCK), ("lean-dev-flow:reviewer", REVIEW_PLAN)):
            self.assertEqual(self.call(kind, prompt=prompt), (None, ""), (kind, prompt))

    def test_the_block_of_review_plan_passes_the_brief_check(self):
        self.assertEqual(self.call("lean-dev-flow:reviewer", prompt=REVIEW_PLAN), (None, ""))
        self.assertEqual(self.call("lean-dev-flow:reviewer", prompt="審這份計畫")[0], "deny")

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

    def test_a_refusal_keeps_the_reminders(self):
        self.usage(80)
        what, said = self.call(prompt="去做 Task 3")
        self.assertEqual(what, "deny")
        self.assertIn("lane.sh new", said)
        self.assertIn("80%", said)
        self.assertEqual(self.call(), (None, ""))                                # it was said, so not again

    def test_only_the_main_conversation(self):
        self.usage(99)
        self.assertEqual(self.call()[0], "deny")
        self.assertEqual(self.call(agent_id="a1", agent_type="lean-dev-flow:implementer"), (None, ""))
        self.assertEqual(self.call(agent_id="a1", agent_type="general-purpose"), (None, ""))
        self.assertEqual(self.call(agent_id="a1", agent_type="lean-dev-flow:lead"), (None, ""))

    def test_two_calls_at_once_say_it_once(self):
        self.usage(80)
        stdin = json.dumps({"session_id": "s4", "transcript_path": self.log, "tool_name": "Agent",
                            "tool_input": {"subagent_type": "lean-dev-flow:implementer", "prompt": BLOCK}})
        env = {**os.environ, "PATH": os.path.join(self.dir, "bin") + os.pathsep + os.environ["PATH"],
               "FAKE_USAGE": os.path.join(self.dir, "usage.txt"), "TMPDIR": self.dir, "CLAUDE_CONFIG_DIR": self.config, "CLAUDE_PLUGIN_ROOT": self.plugin,
               "LEAN_DEV_FLOW_DISPATCH": "", "LEAN_DEV_FLOW_USAGE": "", "LEAN_DEV_FLOW_CONTEXT_STOP": "", "CLAUDE_PROJECT_DIR": ""}
        for _ in range(5):
            procs = [subprocess.Popen([sys.executable, HOOK], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env)
                     for _ in range(8)]
            outs = [p.communicate(stdin)[0] for p in procs]
            self.assertEqual(sum("額度已用 80%" in o for o in outs), 1, outs)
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
