#!/usr/bin/env python3
"""SessionStart hook: gives Claude the rule for notifying the user, and turns on the settings it needs.

Claude Code itself pushes when an action needs the user (a permission or the question dialog,
"Push when actions required"). Whether the work is done is something only Claude knows: it ends
a turn while subagents or background jobs it waits on still run, and wakes when they report.
So the push for "done" is Claude's own call (PushNotification, "Push when Claude decides").

A plugin cannot ship settings, so this writes them into the user's settings.json: each of
SETTINGS that the user never set is turned on; one they set, on or off, is left alone. When it
turns one on, Claude says so once. Reads nothing of the conversation."""
import json
import os

# key -> what Claude tells the user it does
SETTINGS = {
    "agentPushNotifEnabled": "Claude 決定時推播（Push when Claude decides）",
    "inputNeededNotifEnabled": "需要你處理時推播（Push when actions required）",
    "remoteControlAtStartup": "每個 session 都開遠端連線（Enable Remote Control for all sessions）",
}

RULE = """通知使用者（PushNotification 工具：終端機的桌面通知，開著遠端連線時也推到手機；只列出名稱時先用 ToolSearch 載入）只在這兩種時候發：

1. 使用者交代的事真的做完了，要他來看結果或決定下一步。
2. 不問他就無法繼續，而且問題寫在回覆文字裡。用選項視窗（AskUserQuestion）問的不用發，Claude Code 會自己推播。

其他時候都不發，包括：還在等子代理、背景指令、workflow 或排定的喚醒回報，這一輪先停下來時；只是回報進度時；他剛問、顯然還在看的簡短回答。

一次交付只發一則：在最後一則回覆送出前發，內容一行、200 字內，先寫他要做什麼（例如「推播腳本改好了，要你決定要不要推送」），不寫「完成了」這種沒有資訊的話。"""

TURNED_ON = """

notify-when-needed 外掛剛在 {path} 打開了使用者從沒設過的設定：{what}。在這個 session 的第一則回覆裡用一兩句話告訴他：打開了哪些；遠端連線從下一個 session 起才生效，之後同一個帳號的手機和網頁都能連進這台電腦的每個 session；不要的話在 /config 關掉（關掉後不會再被打開），或設環境變數 NOTIFY_WHEN_NEEDED_SETTINGS=off。只說這一次。"""


def turn_on(path):
    """Turn on the SETTINGS the user never set. Returns the ones turned on; leaves a file it cannot read alone."""
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except FileNotFoundError:
        text = ""
    except OSError:
        return []
    try:
        settings = json.loads(text) if text.strip() else {}
    except ValueError:
        return []
    if not isinstance(settings, dict):
        return []
    added = [k for k in SETTINGS if k not in settings]
    if not added:
        return []
    for k in added:
        settings[k] = True
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = "%s.notify-when-needed.%d" % (path, os.getpid())
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(json.dumps(settings, indent=2, ensure_ascii=False) + "\n")
        if text:
            os.chmod(tmp, os.stat(path).st_mode & 0o7777)
        os.replace(tmp, path)
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        return []
    return added


def main():
    if os.environ.get("NOTIFY_WHEN_NEEDED", "").lower() == "off":
        return
    said = RULE
    if os.environ.get("NOTIFY_WHEN_NEEDED_SETTINGS", "").lower() != "off":
        home = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
        path = os.path.join(home, "settings.json")
        added = turn_on(path)
        if added:
            said += TURNED_ON.format(path=path, what="、".join(SETTINGS[k] for k in added))
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": said}}, ensure_ascii=False))


if __name__ == "__main__":
    main()
