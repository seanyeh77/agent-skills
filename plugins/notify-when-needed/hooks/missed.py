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


MARKS = '"origin"', '"promptSource"', '"tool_use"', "<command-"      # a line without any of these is not worth parsing


def missed(path):
    woken = told = False        # did background work start this turn? was a notification sent since the user was last here?
    with open(path, encoding="utf-8") as f:
        for line in f:
            if not any(m in line for m in MARKS):
                continue
            r = json.loads(line)
            if r.get("isSidechain"):
                continue
            here = False        # the user did something
            if r.get("type") == "attachment":           # written while Claude worked: starts no turn
                here = (r["attachment"].get("origin") or {}).get("kind") == "human"
            elif r.get("type") == "user":
                kind = (r.get("origin") or {}).get("kind")
                command = str(r["message"]["content"]).startswith("<command-")      # a slash command has no origin
                here = kind == "human" or command or r.get("promptSource") == "sdk"
                if kind or r.get("promptSource"):       # neither: a tool result, the feedback of a hook, a summary
                    woken = kind in ("task-notification", "peer")                   # a scheduled wake-up has no origin
            elif r.get("type") == "assistant":
                used = {b.get("name") for b in r["message"]["content"] if b.get("type") == "tool_use"}
                told = told or "PushNotification" in used
                here = "AskUserQuestion" in used        # it was answered, or the turn would not have ended
            if here:
                woken = told = False
    return woken and not told


def main():
    call = json.load(sys.stdin)
    if os.environ.get("NOTIFY_WHEN_NEEDED", "").lower() == "off" or call.get("stop_hook_active") is not False:
        return
    if call.get("background_tasks") == [] and missed(call["transcript_path"]):     # an older Claude Code does not say what runs
        print(json.dumps({"decision": "block", "reason": ASK}, ensure_ascii=False))


if __name__ == "__main__":
    main()
