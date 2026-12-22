#!/usr/bin/env python3
"""PreToolUse hook on Agent, for the main conversation (agents' calls are left alone). Before a new agent starts it checks
what nobody remembers to check in the middle of the work:

  usage     before a builder only (it takes a few seconds): `claude -p /usage`, the same numbers as /usage in a session.
            90% or more of the 5-hour or weekly window: what the user chose with the design, the line 額度到上限：繼續, 關鍵路徑
            or 等重置 in the plan of the lane. 等重置, no line, or 100%: no new builder (one cut off half way costs more than waiting). 75% or more: said once. No answer, or text it cannot read: said once, so it is not silently skipped.
  context   300k tokens or more in this conversation: no new builder; finish what runs, `lane.sh status`, hand over.
  brief     an agent of this plugin needs a block that `lane.sh` prints (new, review: the line report:).

A builder is lean-dev-flow:implementer, or an agent from elsewhere whose brief holds a lane block
(branch: lane-...): it will write code. Reviewers and agents that only read are never refused for
usage or context: they write no code. Nor is a builder for a lane that has a review: it finishes work already paid for.
LEAN_DEV_FLOW_DISPATCH=off turns it off; LEAN_DEV_FLOW_USAGE=75,90 and LEAN_DEV_FLOW_CONTEXT_STOP=300000 set the numbers.
Anything unexpected means it says nothing; it never fails."""
import glob, json, os, re, subprocess, sys, tempfile

CONFIG = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
TAIL = 2_000_000          # bytes read from the end of the transcript; one line can be an image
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
    """Highest percentage used of the 5-hour and the weekly (all models) window, or None. The text is not a stable format."""
    try:   # in a private empty folder with user settings only: nobody else's settings, hooks or MCP servers; this hook stays off in it
        with tempfile.TemporaryDirectory() as here:
            r = subprocess.run(["claude", "-p", "/usage", "--setting-sources", "user", "--strict-mcp-config"], capture_output=True,
                               text=True, timeout=7, stdin=subprocess.DEVNULL, cwd=here, env={**os.environ, "LEAN_DEV_FLOW_DISPATCH": "off"})
    except (OSError, subprocess.SubprocessError):
        return None
    found = re.findall(r"(?m)^\s*Current (?:session|week \(all models\)):\s*(\d+)% used", r.stdout)
    return max(map(int, found)) if len(found) == 2 else None


def choice(lane):
    """繼續, 關鍵路徑 or 等重置 from the plan that lane.sh new noted in the lane folder, "" when there is none."""
    try:
        with open(lane + "/plan", encoding="utf-8") as p, open(p.read().strip(), encoding="utf-8") as f:
            said = set(re.findall(r"(?m)^\s*(?:[-*]\s*)?\**額度到上限\**[ \t]*[:：]\**[ \t]*(繼續|關鍵路徑|等重置)[ \t]*(?:[（(。].*)?$", re.sub(r"(?ms)^\s*(```|~~~).*?^\s*\1", "", f.read())))
            return said.pop() if len(said) == 1 else ""   # two different ones, or the form copied with all three, are no answer
    except (OSError, ValueError):
        return ""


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

    used, chosen = usage() if builds else None, choice(lane[1]) if builds and lane else ""
    if used is not None and stop <= used < 100 and chosen in ("繼續", "關鍵路徑"):
        say += ["額度已用 %d%%，使用者選了只做關鍵路徑：只派 `plan_slice.py` 印的 longest chain 上的 task，其他等重置；不用再問。" % used] * (chosen == "關鍵路徑")
    elif used is not None and used >= stop:
        deny.append("額度已用 %d%%：不再派新的實作代理（做到一半被切斷比等重置更貴）。讓進行中的做完並提交，跑 `lane.sh status`，" % used
                    + ("額度用完怎麼做，計畫裡已有使用者的答案，不用再問：排定重置後自己接著做。" if chosen else "告訴使用者重置後接著做；他要繼續的話，在計畫加一行「額度到上限：繼續」（或關鍵路徑）。"))
    elif used is not None and used >= warn and once(session, "usage"):
        say.append("額度已用 %d%%：剩下的工作排優先順序；到 %d%% 時" % (used, stop) + ("照使用者選的「%s」做，不用再問。" % chosen if chosen else "會擋下新的實作代理，先問使用者到時繼續、只做關鍵路徑或等重置，寫進計畫一行「額度到上限：…」。"))
    elif used is None and builds and once(session, "nousage"):
        say.append("讀不到額度（`claude -p /usage` 沒有回答，或印出的格式變了），所以額度快用完時不會擋下新的實作代理。派之前自己跑一次 `claude -p /usage` 看；不要請使用者貼。")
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
