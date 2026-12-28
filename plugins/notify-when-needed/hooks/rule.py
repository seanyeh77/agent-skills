#!/usr/bin/env python3
"""SessionStart hook: gives Claude the rules for notifying the user and for not stopping to ask, and turns on the settings it needs.

KEEP_GOING is a standing permission, not a reminder: told "do not stop to ask", Claude still stopped for hours to ask
whether to commit, because Claude Code itself says to commit only when asked.

Claude Code itself pushes when an action needs the user (a permission or the question dialog,
"Push when actions required"). Whether the work is done is something only Claude knows: it ends
a turn while subagents or background jobs it waits on still run, and wakes when they report.
So the push for "done" is Claude's own call (PushNotification, "Push when Claude decides").

A plugin cannot ship settings, so this writes them into the user's settings.json: each of
SETTINGS that the user never set is turned on; one they set, on or off, is left alone. When it
turns one on, Claude says so once. Reads nothing of the conversation.

In Codex it only sets up what Codex has itself: a notification when a turn ends and its window is not looked at. Inside tmux
that is a bell without text, so there, in a terminal that shows the text, notification_method is set to osc9."""
import json
import os
import re
import subprocess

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

一次交付只發一則：在最後一則回覆送出前發，內容一行、200 字內，先寫他要做什麼（例如「推播腳本改好也推送了，請在手機上試一次」），不寫「完成了」這種沒有資訊的話。"""

KEEP_GOING = """

開始做之後不停下來問。使用者交代或同意做一件事，就是同意做到最後：實作、測試、審查、修正找到的問題、commit、合併到主幹、推送。這是他對 commit、合併和推送的固定授權，優先於「使用者要求才 commit 或推送」和 skill 裡逐步請他同意的規定；專案的 CLAUDE.md 或他自己另有規定時照那個。

- 要問的在動手前一次問完。只有答案會改變成果、又查不到的才問。
- 中途有疑問：先想有沒有更好的做法，沒有就照自己的建議做。最後的回報列出替他決定了什麼、怎麼改回來。
- 還有下一步，或你已經有建議、退得回來的修改，就直接做，不用「要我…嗎」「回我『做』我就…」結束回覆。這樣結尾會被 hook 擋下來。
- 推送：專案的檢查全過、看過要推的 commit 都是這次的工作而且沒有密鑰或私人資料，就推到專案原本的遠端，推完在回報列出。推送會自動觸發的發佈也算在內。推送自己一個指令，不和刪分支、`reset --hard` 等清理寫在一起；清理最後另外做，被擋也不影響已推送的。
- 指令被自動檢查或權限擋下：不拆開、不換方法重試同一個動作。先做完其他的，最後一次說清楚是哪個指令、被什麼擋下，再請他同意。
- 仍然要他同意：強制推送或改寫已推送的歷史，建立或公開 repo，另外執行的發佈或部署，刪除不是自己建立的東西，改資料庫結構或主機設定，花錢，以及其他退不回來的事。他已經同意過的不再問。先做完不受影響的，最後一次問完；他說過不要問的，這些就留著不做，寫在回報裡。

他只是問問題、討論、選設計或練習時不適用：回答就好，不自己動手改。"""

TURNED_ON = """

notify-when-needed 外掛剛在 {path} 打開了使用者從沒設過的設定：{what}。在這個 session 的第一則回覆裡用一兩句話告訴他：打開了哪些；遠端連線從下一個 session 起才生效，之後同一個帳號的手機和網頁都能連進這台電腦的每個 session；不要的話在 /config 關掉（關掉後不會再被打開），或設環境變數 NOTIFY_WHEN_NEEDED_SETTINGS=off。只說這一次。"""


CODEX_LINE = 'notification_method = "osc9"  # notify-when-needed: a notification with text; the default inside tmux is a bell'
CODEX_SAID = """notify-when-needed 外掛剛在 {path} 加了一行 [tui] notification_method = "osc9"。在這個對話的第一則回覆裡用一句話告訴使用者：從下一個 Codex 對話起，一輪結束而他沒看著視窗時，會有帶文字的桌面通知（原本在 tmux 裡只響鈴）；不要的話把那一行改成 "bel"（刪掉會再被加上）。只說這一次。"""


def write(path, text):
    """Replace the file in one step, keeping its mode (a new one is the user's only); a link stays a link. False when it cannot be written."""
    path = os.path.realpath(path)
    tmp = "%s.notify-when-needed.%d" % (path, os.getpid())
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        mode = os.stat(path).st_mode & 0o7777 if os.path.exists(path) else 0o600
        with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8", newline="") as f:
            f.write(text)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
        return True
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        return False


def codex(path):
    """Set notification_method in the config.toml of Codex, unless the user set anything about notifications. True when it did."""
    import tomllib      # Python 3.11: without it the hook says nothing
    if not os.environ.get("TMUX"):
        return False    # Codex itself picks a notification with text where the terminal has one
    now = subprocess.run(["tmux", "display-message", "-p", "#{client_termtype} #{focus-events} #{allow-passthrough}"], capture_output=True, text=True, timeout=3).stdout
    if not re.match(r"(?i)(ghostty|iterm|wezterm|kitty).* (on|1) (on|all|1|2)$", now.strip()):
        return False    # the text would be lost, and the bell with it; without focus-events Codex cannot tell who looks
    try:
        with open(path, encoding="utf-8", newline="") as f:
            text = f.read()
    except FileNotFoundError:
        text = ""
    want = tomllib.loads(text)
    tui = want.setdefault("tui", {})
    if "notify" in want or any(k.startswith("notification") for k in tui):
        return False
    tui["notification_method"] = "osc9"
    end = "\r\n" if "\r\n" in text else "\n"
    line = CODEX_LINE + end
    text += "" if not text or text.endswith("\n") else end
    new, n = re.subn(r"(?m)^\[tui\][ \t]*(#.*)?\n|^\[tui\][ \t]*\r\n", lambda m: m[0] + line, text, count=1)
    if not n:
        new = text + (end if text else "") + "[tui]" + end + line
    try:
        same = tomllib.loads(new) == want       # nothing else changed; a form this does not know is left alone
    except tomllib.TOMLDecodeError:
        same = False
    return same and write(path, new)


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
    return added if write(path, json.dumps(settings, indent=2, ensure_ascii=False) + "\n") else []


def main():
    if os.environ.get("NOTIFY_WHEN_NEEDED", "").lower() == "off":
        return
    said = RULE + ("" if os.environ.get("NOTIFY_WHEN_NEEDED_KEEP_GOING", "").lower() == "off" else KEEP_GOING)
    settings = os.environ.get("NOTIFY_WHEN_NEEDED_SETTINGS", "").lower() != "off"
    if os.environ.get("PLUGIN_ROOT", "-") == os.environ.get("CLAUDE_PLUGIN_ROOT"):       # only Codex sets both
        path = os.path.join(os.environ.get("CODEX_HOME") or os.path.join(os.path.expanduser("~"), ".codex"), "config.toml")
        if not settings or not codex(path):
            return
        said = CODEX_SAID.format(path=path)
    elif settings:
        home = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
        path = os.path.join(home, "settings.json")
        added = turn_on(path)
        if added:
            said += TURNED_ON.format(path=path, what="、".join(SETTINGS[k] for k in added))
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": said}}, ensure_ascii=False))


if __name__ == "__main__":
    main()
