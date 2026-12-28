#!/usr/bin/env python3
"""python3 test_asked.py: the Stop hook as Claude Code calls it, on transcripts made here."""
import json, os, shutil, subprocess, tempfile, unittest

import asked

HOOKS = os.path.dirname(os.path.abspath(__file__))
HUMAN = {"type": "user", "isSidechain": False, "origin": {"kind": "human"}, "message": {"content": "x"}}
BLOCKED = {"type": "user", "isSidechain": False, "isMeta": True, "message": {"content": "Stop hook feedback:\n" + asked.SAID}}
RESULT = {"type": "user", "isSidechain": False, "message": {"content": [{"type": "tool_result", "content": '"origin"'}]}}


def tool(name):
    return {"type": "assistant", "isSidechain": False, "message": {"content": [{"type": "tool_use", "name": name, "input": {}}]}}


WORK, PUSH = tool("Bash"), tool("PushNotification")


class Asked(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)

    def blocks(self, *rows, reply="改好了。\n\n要我推送嗎？", env=None, raw="", drop=(), **call):
        path = self.dir + "/t.jsonl"
        with open(path, "w") as f:
            f.write("".join(json.dumps(r) + "\n" for r in rows) + raw)
        call = {"hook_event_name": "Stop", "stop_hook_active": False, "transcript_path": path, "last_assistant_message": reply, **call}
        with open(os.path.join(HOOKS, "hooks.json")) as f:
            command = json.load(f)["hooks"]["Stop"][0]["hooks"][1]["command"]
        e = {k: v for k, v in os.environ.items() if not k.startswith("NOTIFY_WHEN_NEEDED") and k != "PLUGIN_ROOT"}
        r = subprocess.run(["sh", "-c", command], input=json.dumps({k: v for k, v in call.items() if k not in drop}), capture_output=True,
                           text=True, env={**e, "CLAUDE_PLUGIN_ROOT": os.path.dirname(HOOKS), **(env or {})}, timeout=10)
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        if r.stdout:
            self.assertEqual(json.loads(r.stdout), {"decision": "block", "reason": asked.SAID})
        return bool(r.stdout)

    def test_replies_that_ask(self):
        for end in ("要我把 `d33fe3c` 推送到 `agent-skills` 的 `origin/main` 嗎？", "如果你同意，回我「做」，我就把建議的五項做完、測試並推送。", "要照這個版面開始改嗎？要改的地方直接告訴我。",
                    "回我「推」，我就推送，不會再問別的。", "**可以照這個順序做嗎？**", "需要的話我再補上測試。", "Should I commit this and fast-forward master?", "Want me to push it?",
                    "要不要現在開始 J1？"):
            self.assertTrue(asked.asks("做好了。\n\n" + end), end)

    def test_the_word_for_a_go_ahead_is_not_a_report(self):
        for word in ("做", "好", "可以了", "推送", "完成它"):
            self.assertTrue(asked.asks(f"回覆「{word}」我就開始。"), word)

    def test_replies_that_do_not(self):
        for end in ("已推送 `d33fe3c`，檢查全過。", "填完再想一下：producer 停下來的時候，mutex 有沒有還回去？", "> 要我推送嗎？", "```\n要我推送嗎？\n```", "如果切到中文偶爾沒反應，告訴我。",
                    "你想用哪個資料庫？", "hook 會擋下 `要我推送嗎？` 這種結尾。", "Why does `should I?` fail?", "",
                    "下載完成後回覆「放好了」，我會從這個資料夾分析，接著依先前的順序修改平台。",
                    "這兩個 repo 建立後，回覆「建好了」，我會推送課程並清除歷史裡的課程內容。", "回我「上傳完成」，我就接著做。"):
            self.assertFalse(asked.asks("要我推送嗎？\n\n做好了。\n\n" + end), end)

    def test_blocks_and_stops_blocking(self):
        self.assertTrue(self.blocks(HUMAN))
        self.assertTrue(self.blocks(HUMAN, WORK, RESULT))
        self.assertFalse(self.blocks(HUMAN, WORK, reply="推送好了。"))
        self.assertFalse(self.blocks(HUMAN, BLOCKED, stop_hook_active=True))                      # Claude looked again: the question stands
        self.assertFalse(self.blocks(HUMAN, BLOCKED, PUSH, RESULT, stop_hook_active=True))
        self.assertTrue(self.blocks(HUMAN, BLOCKED, WORK, RESULT, stop_hook_active=True))         # did the work, then asked about the next step
        self.assertFalse(self.blocks(HUMAN, *[BLOCKED, WORK] * asked.LIMIT, stop_hook_active=True))
        self.assertTrue(self.blocks(HUMAN, *[BLOCKED, WORK] * asked.LIMIT, HUMAN))

    def test_switches(self):
        for env in ({"NOTIFY_WHEN_NEEDED": "off"}, {"NOTIFY_WHEN_NEEDED_KEEP_GOING": "off"}, {"PLUGIN_ROOT": os.path.dirname(HOOKS)}):
            self.assertFalse(self.blocks(HUMAN, env=env), env)
        self.assertFalse(self.blocks(HUMAN, permission_mode="plan"))

    def test_silent_when_anything_is_unexpected(self):
        for drop in ("last_assistant_message", "transcript_path"):
            self.assertFalse(self.blocks(HUMAN, drop=(drop,)), drop)
        self.assertFalse(self.blocks(HUMAN, raw='{"origin": broken\n'))


if __name__ == "__main__":
    unittest.main()
