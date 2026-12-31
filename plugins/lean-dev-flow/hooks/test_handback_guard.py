#!/usr/bin/env python3
"""python3 test_handback_guard.py: the hook as Claude Code calls it when an agent hands back its report."""
import json, os, shutil, subprocess, sys, tempfile, unittest
os.environ["LEAN_DEV_FLOW_LOG"] = "off"   # the hooks run by these tests do not count as real use

HERE = os.path.dirname(os.path.abspath(__file__))
HOOK = os.path.join(HERE, "handback_guard.py")
QUESTIONS = os.path.join(HERE, "..", "shared", "failure-questions.md")


def count_questions():
    with open(QUESTIONS, encoding="utf-8") as f:
        return sum(1 for l in f if l[:1].isdigit())


class Handback(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()                     # the hook's temp folder (TMPDIR)
        self.addCleanup(self.tmp.cleanup)
        # Reports must be outside any temp folder, as lanes are: a folder next to this test, removed afterwards.
        self.repo = tempfile.mkdtemp(prefix=".test-repo-", dir=HERE)
        self.addCleanup(shutil.rmtree, self.repo, True)
        subprocess.run(["git", "init", "-q", self.repo], check=True)
        self.lane = os.path.join(self.repo, "lanes", "x")              # as lane.sh new registers it
        os.makedirs(self.lane)
        self.write(os.path.join(self.repo, "lanes"), os.path.join(self.repo, ".git", "lean-dev-flow-lanes"))
        self.report = os.path.join(self.lane, "report.md")
        self.n = count_questions()
        self.write("\n".join("%d. test/x.test.ts > case %d" % (i, i) for i in range(1, self.n + 1)))
        self.short = "完成\ncommit abc1234\n測試 12／0\n放錯 8／8\n要決定的事：無\n報告：%s" % self.report

    def write(self, text, path=None):
        with open(path or self.report, "w", encoding="utf-8") as f:
            f.write(text)

    def call(self, msg=None, kind="lean-dev-flow:implementer", agent="a1", hook=HOOK, stdin=None, env=None):
        stdin = stdin if stdin is not None else json.dumps({"tool_name": "SubagentHandback", "agent_type": kind,
                                                             "agent_id": agent, "cwd": self.repo,
                                                             "tool_input": {"message": msg}})
        r = subprocess.run([sys.executable, hook], input=stdin, capture_output=True, text=True,
                           env={**os.environ, "TMPDIR": self.tmp.name, "LEAN_DEV_FLOW_HANDBACK": "", **(env or {})})
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        if not r.stdout:
            return ""
        out = json.loads(r.stdout)["hookSpecificOutput"]
        self.assertEqual((out["hookEventName"], out["permissionDecision"]), ("PreToolUse", "deny"))
        return out["permissionDecisionReason"]

    def test_a_good_hand_back_passes_and_is_kept_next_to_the_report(self):
        self.assertEqual(self.call(self.short), "")
        with open(os.path.join(self.lane, "handback.md"), encoding="utf-8") as f:
            self.assertEqual(f.read(), self.short + "\n")

    def test_kept_only_inside_the_registered_lanes_and_never_through_a_link(self):
        outside = os.path.join(self.repo, "elsewhere")
        os.makedirs(outside)
        report = os.path.join(outside, "report.md")
        shutil.copy(self.report, report)
        self.assertEqual(self.call(self.short.replace(self.report, report)), "")
        self.assertFalse(os.path.exists(os.path.join(outside, "handback.md")))
        target = os.path.join(self.repo, "target.txt")
        self.write("keep", target)
        os.symlink(target, os.path.join(self.lane, "handback.md"))
        self.assertEqual(self.call(self.short, agent="a2"), "")
        with open(target, encoding="utf-8") as f:
            self.assertEqual(f.read(), "keep")
        os.remove(os.path.join(self.lane, "handback.md"))
        os.link(target, os.path.join(self.lane, "handback.md"))       # a hard link is replaced, not written through
        self.assertEqual(self.call(self.short, agent="a4"), "")
        with open(target, encoding="utf-8") as f:
            self.assertEqual(f.read(), "keep")
        self.assertEqual(sorted(os.listdir(self.lane)), ["handback.md", "report.md"])
        os.remove(os.path.join(self.repo, ".git", "lean-dev-flow-lanes"))
        os.remove(os.path.join(self.lane, "handback.md"))
        self.assertEqual(self.call(self.short, agent="a3"), "")
        self.assertFalse(os.path.exists(os.path.join(self.lane, "handback.md")))

    def test_only_characters_count(self):
        for i, lines in enumerate((9, 20)):
            msg = self.short + "".join("\n行 %d" % j for j in range(lines - 6))
            self.assertEqual(len([l for l in msg.splitlines() if l.strip()]), lines)
            self.assertLessEqual(len(msg), 1500)
            self.assertEqual(self.call(msg, agent="l%d" % i), "", lines)
        said = self.call("完成\n報告：%s\n%s" % (self.report, "字" * 1500), agent="a2")
        self.assertIn("上限 1500 字", said)
        self.assertNotIn("行、", said)                                       # no line count any more
        exact = "完成\n報告：%s\n" % self.report
        self.assertEqual(self.call(exact + "字" * (1500 - len(exact)), agent="a3"), "")      # 1500 is still fine
        self.assertIn("1501 字", self.call(exact + "字" * (1501 - len(exact)), agent="a4"))

    def test_every_decision_file_is_named_in_the_report(self):
        answers = "\n".join("%d. test/x.test.ts > case %d" % (i, i) for i in range(1, self.n + 1))
        names = ["幣別換算.md", "cache-ttl.md", "a.md"]
        self.write("".join("/proj/docs/decisions/%s\n" % n for n in names) + "\n", os.path.join(self.lane, "decisions"))
        self.write(answers + "\n決定：cache-ttl.md 已實作 abc1234\n")
        said = self.call(self.short)
        self.assertIn("幣別換算.md", said)
        self.assertIn("a.md", said)
        self.assertNotIn("cache-ttl.md", said)
        self.write(answers + "\n決定：\n- 幣別換算.md 已實作 abc1234\n- cache-ttl.md 沒做：等使用者\n- a.md 已實作\n")
        self.assertEqual(self.call(self.short, agent="a2"), "")
        self.write(answers + "\n")
        self.assertTrue(self.call(self.short, agent="a3"))
        self.assertTrue(self.call(self.short, agent="a3"))
        self.assertEqual(self.call(self.short, agent="a3"), "")              # still twice at most
        os.remove(os.path.join(self.lane, "decisions"))
        self.assertEqual(self.call(self.short, agent="a4"), "")              # no decisions file: as before
        self.write("", os.path.join(self.lane, "decisions"))
        self.assertEqual(self.call(self.short, agent="a5"), "")              # an empty list asks for nothing

    def test_other_agents_of_the_plugin_need_no_fixed_questions(self):
        self.write("# 報告\n沒有固定題。\n")
        self.assertEqual(self.call(self.short, kind="lean-dev-flow:other", agent="k0"), "")
        self.assertIn("固定題", self.call(self.short, kind="lean-dev-flow:implementer", agent="k3"))

    def test_no_report_file(self):
        self.assertIn("報告檔", self.call("完成，沒有報告"))
        self.assertIn("報告檔", self.call("完成\n報告：%s" % os.path.join(self.lane, "none.md"), agent="a2"))
        self.write("")
        self.assertIn("報告檔", self.call(self.short, agent="a3"))

    def test_every_question_answered_on_its_own_line(self):
        self.write("1. a\n2. b\n3. c\n")
        said = self.call(self.short)
        missing = "、".join(str(i) for i in range(4, self.n + 1))
        self.assertIn("第 %s 題" % missing, said)
        self.write("\n".join("- **%d.** 不適用：沒有除法" % i for i in range(1, self.n + 1)))
        self.assertEqual(self.call(self.short, agent="a2"), "")
        self.write("\n".join("第 %d 題：test/x.test.ts" % i for i in range(1, self.n + 1)))
        self.assertEqual(self.call(self.short, agent="a3"), "")
        self.write("說明裡提到 1. 和 2.\n" + "\n".join("見 %d." % i for i in range(1, self.n + 1)))   # not at line start
        self.assertIn("第 1、", self.call(self.short, agent="a4"))

    def test_one_line_may_answer_several_questions(self):
        n = self.n
        for i, text in enumerate(("1. a\n2–%d. 不適用：只改測試" % n, "- 1-3：a\n4 ～ %d（同上一輪）：b" % n, "1、2/3: a\n%s. b" % "、".join(map(str, range(4, n + 1))),
                                  "1. a。" + "。 ".join("%d. b" % i for i in range(2, n + 1)))):
            self.write(text)
            self.assertEqual(self.call(self.short, agent="g%d" % i), "", text)
        for i, (text, first) in enumerate((("1. a，見 2–%d. 的說明" % n, 2), ("1、3 個測試", 2), ("2026-12-09：a", 1), ("9–1. a", 1), ("4–%d. a" % n, 1))):
            self.write(text)
            self.assertIn("第 %d" % first, self.call(self.short, agent="w%d" % i), text)

    def test_the_report_is_judged_and_not_a_file_named_before_it(self):
        plan = os.path.join(self.repo, "plan.md")
        self.write("1. not a report\n", plan)
        self.assertEqual(self.call("照 %s 做完\n%s" % (plan, self.short)), "")
        self.assertTrue(os.path.exists(os.path.join(self.lane, "handback.md")))

    def test_the_count_follows_the_shared_questions(self):
        self.assertGreaterEqual(self.n, 8)
        plugin = tempfile.mkdtemp(prefix=".test-plugin-", dir=HERE)
        self.addCleanup(shutil.rmtree, plugin, True)
        os.makedirs(os.path.join(plugin, "hooks"))
        os.makedirs(os.path.join(plugin, "shared"))
        hook = shutil.copy(HOOK, os.path.join(plugin, "hooks"))
        shutil.copy(os.path.join(HERE, "hook_log.py"), os.path.join(plugin, "hooks"))
        self.write("## 固定題\n\n1. **一**：…\n2. **二**：…\n3. **三**：…\n", os.path.join(plugin, "shared", "failure-questions.md"))
        self.write("1. a\n2. b\n3. c\n")
        self.assertEqual(self.call(self.short, hook=hook), "")
        self.assertIn("第 4、", self.call(self.short, agent="a2"))      # the real file asks more
        os.remove(os.path.join(plugin, "shared", "failure-questions.md"))
        self.write("1. a\n")
        self.assertEqual(self.call(self.short, hook=hook, agent="a3"), "")   # no list to compare with: not checked

    def test_reviewer_first_lines(self):
        answers = "\n".join("%d. 重驗：test/x.test.ts" % i for i in range(1, self.n + 1))
        reviewer = dict(kind="lean-dev-flow:reviewer")
        self.write("擋合併 0\n應修 2\n小問題 1\n\n" + answers)
        self.assertEqual(self.call(self.short, **reviewer), "")
        self.write("擋合併：1\n應修: 0\n小問題 12\n" + answers)
        self.assertEqual(self.call(self.short, agent="a1b", **reviewer), "")
        for i, head in enumerate(("# 審查\n擋合併 0\n應修 2\n小問題 1",      # not the first line
                                  "擋合併 0、應修 2、小問題 1",                   # one line
                                  "應修 2\n擋合併 0\n小問題 1",                  # order
                                  "擋合併 無\n應修 2\n小問題 1",                 # no number
                                  "擋合併 0\n應修 2")):
            self.write(head + "\n" + answers)
            self.assertIn("前三行", self.call(self.short, agent="r%d" % i, **reviewer), head)

    def test_report_in_a_temp_folder(self):
        tmp_report = os.path.join(self.tmp.name, "r.md")
        self.write("\n".join("%d. x" % i for i in range(1, self.n + 1)), tmp_report)
        self.assertIn("暫存目錄", self.call("完成\n報告：" + tmp_report))

    def test_refuses_twice_then_lets_it_through(self):
        self.assertTrue(self.call("完成", agent="same"))
        self.assertIn("第 2 次", self.call("完成", agent="same"))
        self.assertEqual(self.call("完成", agent="same"), "")
        self.assertTrue(self.call("完成", agent="other"))

    def test_only_agents_of_this_plugin(self):
        self.assertEqual(self.call("x" * 5000, kind="general-purpose"), "")
        self.assertIn("上限", self.call("x" * 5000, kind="lean-dev-flow:reviewer"))
        self.assertEqual(self.call("x" * 5000, kind=""), "")
        self.assertEqual(self.call("x", stdin=json.dumps({"tool_name": "SubagentHandback", "tool_input": {"message": "x"}})), "")
        self.assertEqual(self.call("x", stdin=json.dumps({"tool_name": "Bash", "agent_type": "lean-dev-flow:implementer",
                                                          "agent_id": "a", "tool_input": {"command": "ls"}})), "")

    def test_setting_and_anything_unexpected(self):
        self.assertEqual(self.call("完成", env={"LEAN_DEV_FLOW_HANDBACK": "off"}), "")
        for stdin in ("", "{", "[]", "{}", '{"tool_name":"SubagentHandback","agent_type":"lean-dev-flow:implementer","tool_input":null}',
                      '{"tool_name":"SubagentHandback","agent_type":7}'):
            self.call(stdin=stdin)                                       # exit 0, nothing on stderr


if __name__ == "__main__":
    unittest.main()
