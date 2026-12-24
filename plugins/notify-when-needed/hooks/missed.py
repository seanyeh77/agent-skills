#!/usr/bin/env python3
"""Stop hook: asks Claude once for the notification it forgot, in the case where it is forgotten.

That case: background work (a command, a subagent) ended and woke Claude, nothing runs in the background any more, and since
the user last wrote no notification was sent. The user may have gone away while it ran. A turn that the user started, or a
scheduled wake-up, is left alone. Claude still decides: when there is nothing to tell, it just ends.

It looks at who started each turn and at the names of the tools used, never at what was written. The transcript is an
internal format: anything unexpected means silence."""
import json
import os
import sys

ASK = """這一輪是背景工作做完才叫醒你的，現在沒有背景工作在跑，而使用者上次說話之後你還沒發過通知，他可能已經離開。
如果事情做完了，或在等他決定：現在用 PushNotification 發一則（只列出名稱時先用 ToolSearch 載入），一行，先寫他要做什麼；剛才的回覆他看得到，不要重寫，發完用一句話結束。
如果還有事要接著做就繼續做；沒有需要他知道的，就用一句話結束，不發。（notify-when-needed；關閉：NOTIFY_WHEN_NEEDED=off）"""


def missed(path):
    woken = told = False
    with open(path, encoding="utf-8") as f:
        for line in f:
            if '"origin"' not in line and '"tool_use"' not in line:     # most lines: not worth parsing
                continue
            r = json.loads(line)
            if r.get("isSidechain"):
                continue
            if r.get("type") == "user" and r.get("origin"):
                kind = r["origin"].get("kind")
                woken = kind in ("task-notification", "peer")
                told = told and kind != "human"
            elif r.get("type") == "assistant":
                told = told or any(b.get("type") == "tool_use" and b.get("name") in ("PushNotification", "AskUserQuestion")
                                   for b in r["message"]["content"])
    return woken and not told


def main():
    call = json.load(sys.stdin)
    if os.environ.get("NOTIFY_WHEN_NEEDED", "").lower() == "off" or call.get("stop_hook_active") is not False:
        return
    if call.get("background_tasks") == [] and missed(call["transcript_path"]):     # an older Claude Code does not say what runs
        print(json.dumps({"decision": "block", "reason": ASK}, ensure_ascii=False))


if __name__ == "__main__":
    main()
