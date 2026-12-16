#!/usr/bin/env python3
"""PreToolUse hook for Bash: refuses three ways of waiting that do not return when the awaited thing has happened, and
says what to use. All cost real time: a `tail -f LOG | grep -m1 WORD` ends only when LOG grows again after the match
(or at the timeout), a loop on `pgrep -f WORD` finds its own command line, and a command that ends in `&` sends no
notification when the job ends. A `server & …; kill %1` in the middle of a command is left alone.

LEAN_DEV_FLOW_WAIT=off turns it off. Anything unexpected means it says nothing; it never fails a tool call."""
import json, os, re, sys

WAYS = (
    (re.compile(r"\btail\b[^|;&\n]*\s-[A-Za-eg-z0-9]*[fF]\b[^|;&\n]*\|\s*(e|f)?grep\b[^|;&\n]*\s-[A-Za-z0-9]*[qm]"),
     "`tail -f … | grep -m1/-q` 在比對到之後不會結束：tail 要等檔案再多寫一行才會停，檔案不再變長時會一直等到逾時。"),
    (re.compile(r"\b(while|until)\b[^\n]*\bpgrep\s+(-\w+\s+)*-\w*f"),
     "`pgrep -f` 的等待迴圈會比對到自己的指令列，可能永遠不結束。"),
    (re.compile(r"(?<![&|>])&\s*(disown\s*)?$"),
     "以 `&` 結尾的指令結束時不會有通知。協調者改用工具的 run_in_background。"),
)
USE = ("改用這份 skill 的 `scripts/bg.sh run 名稱 指令…` 啟動，再用 `scripts/bg.sh wait 名稱` 等：指令一結束就回來，並印出結尾、"
       "失敗的行和結束碼。已經在跑的程序用 `tail --pid=<pid> -f /dev/null` 等它結束。（lean-dev-flow；關閉：LEAN_DEV_FLOW_WAIT=off）")


def main():
    if os.environ.get("LEAN_DEV_FLOW_WAIT", "").strip().lower() in ("off", "0", "false", "no"):
        return
    call = json.load(sys.stdin)
    command = ((call.get("tool_input") or {}).get("command") or "").strip()
    if call.get("tool_name") != "Bash" or "--pid" in command:
        return
    for way, why in WAYS:
        if way.search(command):
            print(json.dumps({"hookSpecificOutput": {
                "hookEventName": "PreToolUse", "permissionDecision": "deny",
                "permissionDecisionReason": why + USE}}, ensure_ascii=False))
            return


if __name__ == "__main__":
    try:
        import hook_log   # next to this file: counts what the hook did
    except Exception:
        hook_log = None
    if hook_log:
        hook_log.run("wait_guard", main)
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
