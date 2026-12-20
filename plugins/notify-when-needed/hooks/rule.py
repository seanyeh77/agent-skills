#!/usr/bin/env python3
"""SessionStart hook: gives Claude the rule for notifying the user (desktop, and phone while Remote Control is on). Reads nothing of the conversation.

Claude Code itself pushes when an action needs the user (a permission or the question dialog,
"Push when actions required"). Whether the work is done is something only Claude knows: it ends
a turn while subagents or background jobs it waits on still run, and wakes when they report.
So the push for "done" is Claude's own call (PushNotification, "Push when Claude decides")."""
import json
import os

RULE = """通知使用者（PushNotification 工具：終端機的桌面通知，開著遠端連線時也推到手機；只列出名稱時先用 ToolSearch 載入）只在這兩種時候發：

1. 使用者交代的事真的做完了，要他來看結果或決定下一步。
2. 不問他就無法繼續，而且問題寫在回覆文字裡。用選項視窗（AskUserQuestion）問的不用發，Claude Code 會自己推播。

其他時候都不發，包括：還在等子代理、背景指令、workflow 或排定的喚醒回報，這一輪先停下來時；只是回報進度時；他剛問、顯然還在看的簡短回答。

一次交付只發一則：在最後一則回覆送出前發，內容一行、200 字內，先寫他要做什麼（例如「推播腳本改好了，要你決定要不要推送」），不寫「完成了」這種沒有資訊的話。"""

if os.environ.get("NOTIFY_WHEN_NEEDED", "").lower() != "off":
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": RULE}}, ensure_ascii=False))
