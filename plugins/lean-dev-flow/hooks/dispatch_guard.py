#!/usr/bin/env python3
"""PreToolUse hook on Agent, for the main conversation (agents' calls are left alone). Before a new agent starts it checks
what nobody remembers to check in the middle of the work:

  usage     before a builder and this plugin's agents (a few seconds): `claude -p /usage`, the same numbers as /usage in a session.
            97% or more of the 5-hour or weekly window: no new builder, unless the plan of the lane says 額度到上限：繼續 or
            關鍵路徑; at 100% none. 75% or more: the CronCreate call that wakes the conversation after the reset, once for each
            reset and with every refusal (Claude Code's own waiting leaves out Remote Control and resets over a day away). 90% of
            the week: once, that the user can use a reset. No answer, or text it cannot read: said once, not silently skipped.
  brief     an agent of this plugin needs a block that `lane.sh` prints (new, review: the line report:).

A builder is lean-dev-flow:implementer, or an agent from elsewhere whose brief holds a lane block (branch: lane-...). Agents
that write no code are never refused for usage, nor is a builder for a lane that has a review: it finishes work already paid for.
LEAN_DEV_FLOW_DISPATCH=off turns it off; LEAN_DEV_FLOW_USAGE=75,97 sets the first and the last number. Anything unexpected: silence."""
import contextlib, datetime, glob, json, os, re, subprocess, sys, tempfile

WAKE = "額度重置了：沒做完的接著做。跑 lane.sh status，被切斷的代理用 SendMessage 接續，再照清單派下一段；都做完了、本來就在做、或使用者叫停了，就不用做什麼。"


def usage():
    """[(% used, cron time after the reset or "")] of the 5-hour and the weekly (all models) window, or None. Not a stable format."""
    try:   # in a private empty folder with user settings only: nobody else's settings, hooks or MCP servers; this hook stays off in it
        with tempfile.TemporaryDirectory() as here:
            r = subprocess.run(["claude", "-p", "/usage", "--setting-sources", "user", "--strict-mcp-config"], capture_output=True,
                               text=True, timeout=7, stdin=subprocess.DEVNULL, cwd=here, env={**os.environ, "LEAN_DEV_FLOW_DISPATCH": "off"})
    except (OSError, subprocess.SubprocessError):
        return None
    found = re.findall(r"(?m)^\s*Current (?:session|week \(all models\)):\s*(\d+)% used(.*)$", r.stdout)
    return [(int(x), after(rest)) for x, rest in found] if len(found) == 2 else None


def after(text):   # "... resets Dec 24, 4:50pm (UTC)" or "... resets 3pm", in local time as cron is
    m = re.search(r"resets (?:([A-Z][a-z]{2}) (\d+),? (?:at )?)?(\d+)(?::(\d+))?([ap]m)", text)
    with contextlib.suppress(ValueError, TypeError):
        now = datetime.datetime.now()
        at = now.replace(hour=int(m[3]) % 12 + 12 * (m[5] == "pm"), minute=int(m[4] or 0)) if m else None
        at = at.replace(month="JanFebMarAprMayJunJulAugSepOctNovDec".index(m[1]) // 3 + 1, day=int(m[2])) if m[1] else at + datetime.timedelta(at < now)
        return "{0.minute} {0.hour} {0.day} {0.month} *".format(at + datetime.timedelta(minutes=3))
    return ""


def choice(lane):
    """繼續, 關鍵路徑 or 等重置 from the plan that lane.sh new noted in the lane folder, "" when there is none."""
    with contextlib.suppress(OSError, ValueError), open(lane + "/plan", encoding="utf-8") as p, open(p.read().strip(), encoding="utf-8") as f:
        said = set(re.findall(r"(?m)^\s*(?:[-*]\s*)?\**額度到上限\**[ \t]*[:：]\**[ \t]*(繼續|關鍵路徑|等重置)[ \t]*(?:[（(。].*)?$", re.sub(r"(?ms)^\s*(```|~~~).*?^\s*\1", "", f.read())))
        return said.pop() if len(said) == 1 else ""   # two different ones, or the form copied with all three, are no answer
    return ""


def once(session, what):
    mark = os.path.join(tempfile.gettempdir(), "lean-dev-flow-said-%d-%s-%s" % (
        os.getuid() if hasattr(os, "getuid") else 0, re.sub(r"[^\w-]", "", session), re.sub(r"\W+", "-", what)))
    with contextlib.suppress(OSError):   # O_EXCL: of two calls at the same moment only one says it. No room for a mark: not said, but a refusal goes out
        os.close(os.open(mark, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600))
        return True
    return False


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
    warn, stop = (float(x) for x in (os.environ.get("LEAN_DEV_FLOW_USAGE") or "75,97").split(","))
    deny, say = [], []
    windows, chosen = usage() if builds or ours else None, choice(lane[1]) if builds and lane else ""
    used, week = (max(w[0] for w in windows), windows[1][0]) if windows else (None, 0)
    full = builds and used is not None and used >= (100 if chosen in ("繼續", "關鍵路徑") else stop)
    for what, (percent, at) in zip(("5 小時", "每週"), windows or ()):
        if percent >= warn and (full and percent >= stop or once(session, "wake-" + (at or what))):
            say.append("%s額度已用 %d%%：現在就用 CronCreate 排好重置後繼續（CronList 已有同一次重置的就不用），用完後才會自己醒來：cron「%s」、recurring false、prompt「%s」。" % (what, percent, at or "看 /usage 的重置時間，加 3 分鐘", WAKE))
    if week >= 90 and once(session, "reset"):
        say.append("每週額度已用 %d%%：通知使用者一次，手上有額度重置的話現在可以按了；不用等回答，進行中的工作不停。" % week)
    if builds and week >= warn and chosen != "繼續" and once(session, "usage-week"):   # the 5-hour one is soon back
        say.append("這週快用完了，只開第一版要的（`plan_slice.py` 的清單標 [第一版]；沒標就照先後）。")
    if full:
        deny.append("額度已用 %d%%：先不派新的實作代理。讓進行中的做完並提交，跑 `lane.sh status`；重置後（排好的時間到，或使用者按了重置）直接接著派，不用問使用者。" % used)
    elif used is not None and used >= stop and chosen == "關鍵路徑":
        say.append("額度已用 %d%%，使用者選了只做關鍵路徑：只派 `plan_slice.py` 印的 longest chain 上的 task，其他等重置；不用再問。" % used)
    elif used is None and (builds or ours) and once(session, "nousage"):
        say.append("讀不到額度（`claude -p /usage` 沒有回答，或印出的格式變了），所以額度快用完時不會擋下新的實作代理。派之前自己跑一次 `claude -p /usage` 看；不要請使用者貼。")
    if ours and not re.search(r"(?m)^\s*report:\s+\S+", brief):
        deny.append("派工訊息裡沒有 `lane.sh new`（實作）或 `lane.sh review`（審查）印出的區塊：先跑它，把整個區塊貼進派工訊息本身（只寫簡報檔的路徑不算），代理才知道在哪裡做、報告寫到哪裡。")

    # A reminder is marked as said when it is decided, so it goes out with a refusal too, not only on its own.
    out = {"permissionDecision": "deny", "permissionDecisionReason": "".join(deny) + "（lean-dev-flow；關閉：LEAN_DEV_FLOW_DISPATCH=off）"
           + ("另外：" + "".join(say) if say else "")} if deny else {"additionalContext": "".join(say)}
    if deny or say:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", **out}}, ensure_ascii=False))


if __name__ == "__main__":
    import hook_log   # next to this file: runs main, counts what the hook did, exits 0
    hook_log.run("dispatch_guard", main)
