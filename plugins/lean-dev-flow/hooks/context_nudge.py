#!/usr/bin/env python3
"""PostToolUse hook: tells Claude once when the main conversation passes a size, so that it delegates reading or prepares
a handover while that still helps. Everything stays on this machine.

LEAN_DEV_FLOW_CONTEXT=off turns it off; LEAN_DEV_FLOW_CONTEXT=100000,200000 sets other sizes (tokens).

It reads the transcript, an internal format that may change: anything unexpected means it says nothing. It never fails
a tool call."""
import json, os, re, sys, tempfile

SIZES = (150_000, 250_000)
TAIL = 2_000_000          # bytes read from the end of the transcript; one line can be an image
KEYS = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
SAY = (
    "這段對話已有約 {k}k token（lean-dev-flow 提醒，每個門檻一次）。接下來要讀多個檔案或長輸出時，交給代理並只收結論，或只讀需要的段落。"
    "手上的工作照常進行，不用特地告訴使用者。",
    "這段對話已有約 {k}k token（lean-dev-flow 提醒，每個門檻一次）。把手上這一件做完，到下一個交付點時寫好交接摘要"
    "（分支、已決定的事、下一步、沒驗證的項目），建議使用者開新對話接著做。不要為此中斷進行中的工作。",
)


def size_now(path):
    """Tokens the last reply in the main conversation was given; None if not found."""
    with open(path, "rb") as f:
        f.seek(0, os.SEEK_END)
        f.seek(max(0, f.tell() - TAIL))
        lines = f.read().split(b"\n")
    for line in reversed(lines):
        if b'"usage"' not in line:
            continue
        try:
            d = json.loads(line)
        except ValueError:
            continue                     # the first line of the tail is usually cut
        msg = d.get("message")
        if d.get("type") != "assistant" or d.get("isSidechain") or not isinstance(msg, dict):
            continue
        n = sum((msg.get("usage") or {}).get(k) or 0 for k in KEYS)
        if n:                            # replies made up locally (an API error) have zeros
            return n
    return None


def main():
    setting = os.environ.get("LEAN_DEV_FLOW_CONTEXT", "")
    if setting.strip().lower() in ("off", "0", "false", "no"):
        return
    sizes = sorted(int(x) for x in setting.split(",")) if setting.strip() else SIZES
    call = json.load(sys.stdin)
    if call.get("agent_id"):             # a subagent's call: its own size is not in this transcript
        return
    now = size_now(call["transcript_path"])
    if now is None:
        return
    passed = sum(now >= s for s in sizes)
    mark = os.path.join(tempfile.gettempdir(), "lean-dev-flow-%d-%s" % (
        os.getuid() if hasattr(os, "getuid") else 0, re.sub(r"[^\w-]", "", call["session_id"])))
    try:
        with open(mark) as f:
            said = int(f.read() or 0)
    except (OSError, ValueError):
        said = 0
    if passed == said:
        return
    # Also when it went down (after a compaction): then the next time counts again.
    fd = os.open(mark, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(str(passed))
    if passed > said:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PostToolUse",
            "additionalContext": SAY[min(passed, len(SAY)) - 1].format(k=now // 1000)}}))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
