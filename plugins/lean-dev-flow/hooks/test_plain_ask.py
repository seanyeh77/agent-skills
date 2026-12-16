#!/usr/bin/env python3
"""python3 test_plain_ask.py: the Stop hook as Claude Code calls it, with questions written for engineers and for users."""
import json, os, subprocess, sys, unittest
os.environ["LEAN_DEV_FLOW_LOG"] = "off"   # the hooks run by these tests do not count as real use

HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "plain_ask.py")

SCOPE = "同意後我會做到：實作並合併到本機主幹，不推送、不部署。\n"
BAD = ("## 交付\n測試 1185 通過。\n\n## 需要你決定\n1. 外幣持股成本用哪天匯率\n2. 沒有帳單的卡 urgency=4\n"
       "3. 無匯率外幣卡不計入 getCardTotals 且無標示\n4. 無快照的卡在 DataFlags 的呈現\n5. kek_wraps 的種類名稱\n")
GOOD = ("## 交付\n`getCardTotals` 已改，測試 1185 通過。\n\n## 需要你決定：1 件\n**1. 美元股票的成本要用哪一天的匯率換成台幣？**\n"
        "- 你會遇到的情況：3 月用匯率 30 買了 100 美元的股票，現在匯率 32。\n- 選項 A：用買進那天的匯率，成本顯示 3,000 元。\n"
        "- 選項 B：用今天的匯率，成本顯示 3,200 元，每天會變。\n- 我的建議：A。\n\n" + SCOPE)


class PlainAsk(unittest.TestCase):
    def call(self, msg=None, stdin=None, env=None, **more):
        stdin = stdin if stdin is not None else json.dumps({"session_id": "s", "last_assistant_message": msg, **more})
        r = subprocess.run([sys.executable, HOOK], input=stdin, capture_output=True, text=True,
                           env={**os.environ, "LEAN_DEV_FLOW_ASK": "", "LEAN_DEV_FLOW_ASK_ALLOW": "", **(env or {})})
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        if not r.stdout:
            return ""
        out = json.loads(r.stdout)
        self.assertEqual(out["decision"], "block")
        return out["reason"]

    def test_names_from_the_program_are_sent_back(self):
        said = self.call(BAD)
        for name in ("urgency=4", "getCardTotals", "DataFlags", "kek_wraps"):
            self.assertIn(name, said)
        self.assertIn("同意後", said)
        self.assertIn("決定單", said)

    def test_a_decision_sheet_passes(self):
        self.assertEqual(self.call(GOOD), "")       # the name in 交付, before the question, does not count

    def test_no_question_no_check(self):
        self.assertEqual(self.call("全部完成，測試 1185 通過，`kek_wraps` 與 getCardTotals 已更新。"), "")
        self.assertEqual(self.call("## 交付\n完成。\n\n## 需要你決定：無\n\n`a_b` `c_d` `e_f`"), "")
        self.assertEqual(self.call("完成，沒有需要你決定的事。`a_b` `c_d` `e_f`"), "")
        self.assertEqual(self.call("待決定：0 件。`a_b` `c_d` `e_f`"), "")
        self.assertEqual(self.call("## 需要你決定：0 件\n`a_b` `c_d` `e_f`"), "")
        self.assertEqual(self.call("## 沒有需要你決定的事\n`a_b` `c_d` `e_f`"), "")

    def test_without_how_far_a_yes_goes(self):
        said = self.call(GOOD.replace(SCOPE, ""))
        self.assertIn("同意後", said)
        self.assertNotIn("用了程式", said)

    def test_the_scope_line_is_found_by_its_parts_not_its_words(self):
        ask = "## 需要你決定：1 件\n要不要加匯出？\n"
        for line in ("同意 A 後我會做到：實作，不推送。", "- 同意後我會做到：實作。", "**同意後我會做到**：實作。",
                     "1. 同意選項 B 之後，我會做到合併。", "> - **同意後**我會做到：實作。", "  * __同意後我會做到：__實作。",
                     "同意第 2 件後我會做到：實作。"):
            self.assertEqual(self.call(ask + line + "\n"), "", line)
        for line in ("我會做到：實作。", "同意的話我會實作。", "同意後我會實作。", "做到之後同意。", "不同意後我會做到：無。",
                     "你同意後我會做到：實作。", "同意後\n我會做到：實作。", "說明：同意後我會做到實作。"):
            self.assertIn("同意後", self.call(ask + line + "\n"), line)

    def test_a_heading_named_decision_sheet_is_checked_too(self):
        names = "\n1. 要不要改 `a_b`、`c_d` 和 `e_f`？\n"
        said = self.call("## 交付\n完成。\n\n## 決定單\n要不要加匯出？\n")
        self.assertIn("同意後", said)
        self.assertNotIn("用了程式", said)
        self.assertIn("a_b", self.call("### 決定單（2 件）" + names + SCOPE))
        self.assertEqual(self.call("## 決定單\n要不要加匯出？\n" + SCOPE), "")
        self.assertEqual(self.call("## 決定單：無\n`a_b` `c_d` `e_f`"), "")
        self.assertEqual(self.call("照決定單寫好了，沒有要問的。`a_b` `c_d` `e_f`"), "")      # not a heading

    def test_a_progress_message_without_the_heading_is_not_checked(self):
        for msg in ("## 進度\n做完 3 件，還剩 2 件。\n", "## 交付\n完成，`a_b`、`c_d`、`e_f` 已改。\n我會做到合併為止。\n"):
            self.assertEqual(self.call(msg), "", msg)

    def test_the_part_ends_at_the_next_heading_of_the_same_level(self):
        after = "\n## 附錄\n`a_b`、`c_d`、`e_f`、getX、getY\n"
        self.assertEqual(self.call(GOOD + after), "")
        self.assertEqual(self.call(GOOD.replace("## ", "### ") + "\n## 附錄\n`a_b` `c_d` `e_f`"), "")
        # a lower heading inside the part belongs to it
        sub = GOOD + "\n### 細節\n`a_b`、`c_d`、`e_f`\n"
        self.assertIn("a_b", self.call(sub))
        # the scope line counts only inside the part
        moved = GOOD.replace(SCOPE, "") + "\n## 下一步\n" + SCOPE
        self.assertIn("同意後", self.call(moved))

    def test_only_a_heading_with_the_four_characters_is_checked(self):
        names = "\n1. 要不要改 `a_b`、`c_d` 和 `e_f`？\n"
        for msg in ("做完了。以下需要你決定：" + names,                                 # a plain line asks
                    "## 待決定\n" + names, "## 請你選擇\n" + names, "## 需要決定\n" + names,   # other words
                    "需要你決定 # 1\n" + names, "`#` 需要你決定" + names):
            self.assertEqual(self.call(msg), "", msg)
        for msg in ("## 需要你決定" + names, "#需要你決定" + names, "### 這次需要你決定的事（2 件）" + names,
                    "  # 需要你決定" + names, "####### 需要你決定" + names):
            said = self.call(msg)
            self.assertIn("a_b", said, msg)
            self.assertIn("同意後", said, msg)
        said = self.call("以下需要你決定：見下。\n\n## 需要你決定\n" + names)              # a plain line first, the heading later
        self.assertIn("a_b", said)
        # the section ends at the next heading of its own level: indented, and at level 6
        self.assertIn("a_b", self.call("  # 需要你決定\n要不要加匯出？\n" + SCOPE + "## 細節" + names))
        self.assertEqual(self.call("###### 需要你決定\n要不要加匯出？\n" + SCOPE + "###### 附錄" + names), "")
        self.assertIn("同意後", self.call("## 需要你決定：1 件\n要不要加匯出？\n"))    # names are fine, the scope line is not there
        self.assertEqual(self.call("## 需要你決定：1 件\n要不要加匯出？\n" + SCOPE), "")

    def test_two_names_are_fine(self):
        self.assertEqual(self.call(GOOD.replace("- 我的建議：A。", "- 我的建議：A，改 `a_b` 和 `c_d`。")), "")
        self.assertTrue(self.call(GOOD.replace("- 我的建議：A。", "- 我的建議：A，改 `a_b`、`c_d`、`e_f`。")))
        self.assertTrue(self.call(GOOD.replace("- 我的建議：A。", "- 我的建議：A，見 §3.2、§4.1 與 retry_count=3。")))
        self.assertEqual(self.call(GOOD.replace("- 我的建議：A。", "- 我的建議：A，像 GitHub、PostgreSQL 和 TypeScript。")), "")

    def test_allowed_names(self):
        msg = GOOD.replace("- 我的建議：A。", "- 我的建議：A，改 `a_b`、`c_d`、`e_f`。")
        self.assertEqual(self.call(msg, env={"LEAN_DEV_FLOW_ASK_ALLOW": "a_b, c_d"}), "")

    def test_only_once_and_only_the_main_conversation(self):
        self.assertEqual(self.call(BAD, stop_hook_active=True), "")
        self.assertEqual(self.call(BAD, agent_id="a1"), "")

    def test_setting_and_anything_unexpected(self):
        self.assertEqual(self.call(BAD, env={"LEAN_DEV_FLOW_ASK": "off"}), "")
        for stdin in ("", "{", "[]", "{}", '{"last_assistant_message":null}', '{"last_assistant_message":7}'):
            self.assertEqual(self.call(stdin=stdin), "", stdin)


if __name__ == "__main__":
    unittest.main()
