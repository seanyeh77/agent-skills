#!/usr/bin/env python3
"""PreToolUse hook on Agent, for the main conversation (agents' calls are left alone). Before a new agent starts it checks
what nobody remembers to check in the middle of the work:

  usage     the status line wrote the account's rate limits to <config>/lean-dev-flow-usage.json (templates/statusline.sh).
            90% or more of the 5-hour or 7-day window: no new builder (an agent cut off half way costs more than
            waiting). 75% or more: said once. No file (no status line): said once to a builder. Old file or reset window: silence.
  context   300k tokens or more in this conversation: no new builder; finish what runs, `lane.sh status`, hand over.
  brief     an agent of this plugin needs a block that `lane.sh` prints (new, review: the line report:).

A builder is lean-dev-flow:implementer, or an agent from elsewhere whose brief holds a lane block
(branch: lane-...): it will write code. Reviewers and agents that only read are never refused for
usage or context: they write no code. Nor is a builder for a lane that has a review: it finishes work already paid for.
LEAN_DEV_FLOW_DISPATCH=off turns it off; LEAN_DEV_FLOW_USAGE=75,90 and LEAN_DEV_FLOW_CONTEXT_STOP=300000 set the numbers.
Anything unexpected means it says nothing; it never fails."""
import glob, json, os, re, sys, tempfile, time

CONFIG = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
TAIL = 2_000_000          # bytes read from the end of the transcript; one line can be an image
USAGE = os.path.join(CONFIG, "lean-dev-flow-usage.json")
KEYS = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")


def size_now(path):
    """Tokens the last reply of the main conversation was given, or None if not found. The transcript is an internal format."""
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


def usage():
    """Highest used percentage of a window that has not reset, or None."""
    try:
        with open(USAGE) as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None
    now, best = time.time(), None
    for name in ("five_hour", "seven_day"):
        w = d.get(name) or {}
        if isinstance(w.get("used_percentage"), (int, float)) and (w.get("resets_at") or 0) > now:
            best = max(best or 0, w["used_percentage"])
    return best


def once(session, what):
    mark = os.path.join(tempfile.gettempdir(), "lean-dev-flow-said-%d-%s-%s" % (
        os.getuid() if hasattr(os, "getuid") else 0, re.sub(r"[^\w-]", "", session), what))
    try:   # O_EXCL: of two calls at the same moment only one says it
        os.close(os.open(mark, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600))
    except FileExistsError:
        return False
    return True


def main():
    if os.environ.get("LEAN_DEV_FLOW_DISPATCH", "").strip().lower() in ("off", "0", "false", "no"):
        return
    call = json.load(sys.stdin)
    if call.get("agent_id") or call.get("tool_name") != "Agent":
        return
    args = call.get("tool_input") or {}
    kind, brief, session = args.get("subagent_type") or "", args.get("prompt") or "", str(call.get("session_id"))
    ours = kind.startswith("lean-dev-flow:")
    builds = kind.endswith(":implementer") or not ours and bool(re.search(r"branch:\s+lane-", brief))
    lane = re.search(r"(?m)^\s*worktree:[ \t]+(\S.*?)/tree\s*$", brief)
    builds = builds and not (lane and glob.glob(glob.escape(lane[1]) + "/review-*.md"))
    warn, stop = (float(x) for x in (os.environ.get("LEAN_DEV_FLOW_USAGE") or "75,90").split(","))
    deny, say = [], []

    used = usage()
    if used is not None and used >= stop and builds:
        deny.append("額度已用 %d%%：不再派新的實作代理（做到一半被切斷比等重置更貴）。讓進行中的做完並提交，跑 `lane.sh status`，告訴使用者重置後接著做。" % used)
    elif used is not None and used >= warn and once(session, "usage"):
        say.append("額度已用 %d%%：剩下的工作排優先順序，先問使用者要不要等重置；到 %d%% 會擋下新的實作代理。" % (used, stop))
    elif used is None and builds and not os.path.exists(USAGE) and once(session, "nousage"):
        say.append("讀不到額度（沒有 %s）：這台機器還沒設狀態列，所以額度快用完時，不會擋下新的實作代理。問使用者要不要照 lean-dev-flow 的 references/new-project.md「額度顯示」設定（每台機器一次）；不要改成一再請他貼 /usage。" % USAGE)
    try:
        size = size_now(call["transcript_path"])
    except Exception:
        size = None
    limit = int(os.environ.get("LEAN_DEV_FLOW_CONTEXT_STOP") or 300_000)
    if size and size >= limit and builds:
        deny.append("這段對話已有約 %dk token：不再從這裡派新的實作代理。等進行中的交回、合併，跑 `lane.sh status`，把它印的檔案路徑給使用者，請他開新對話接著做。" % (size // 1000))
    if ours and not re.search(r"(?m)^\s*report:\s+\S+", brief):
        deny.append("派工訊息裡沒有 `lane.sh new`（實作）或 `lane.sh review`（審查）印出的區塊：先跑它，把整個區塊貼進派工訊息本身（只寫簡報檔的路徑不算），代理才知道在哪裡做、報告寫到哪裡。")

    # A reminder is marked as said when it is decided, so it goes out with a refusal too, not only on its own.
    if deny:
        out = {"permissionDecision": "deny", "permissionDecisionReason": "".join(deny) + "（lean-dev-flow；關閉：LEAN_DEV_FLOW_DISPATCH=off）"
               + ("另外：" + "".join(say) if say else "")}
    elif say:
        out = {"additionalContext": "".join(say)}
    else:
        return
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", **out}}, ensure_ascii=False))


if __name__ == "__main__":
    import hook_log   # next to this file: runs main, counts what the hook did, exits 0
    hook_log.run("dispatch_guard", main)
