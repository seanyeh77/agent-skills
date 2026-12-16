#!/usr/bin/env python3
"""PreToolUse hook on Agent, for the main conversation and for the lead agent (lean-dev-flow:lead, which stands in for
the coordinator; other agents' calls are left alone). Before a new agent starts it checks what nobody remembers
to check in the middle of the work:

  usage     the status line wrote the account's rate limits to <config>/lean-dev-flow-usage.json (templates/statusline.sh).
            90% or more of the 5-hour or 7-day window: no new builder (an agent cut off half way costs more than
            waiting). 75% or more: said once. No file, an old file or a window that has reset: silence.
  context   300k tokens or more in this conversation (the lead: in its own transcript): no new builder; finish what
            runs, `lane.sh status`, hand over.
  brief     an agent of this plugin needs a block that `lane.sh` prints (new, review, retro: the line report:).
  version   said once: this conversation loaded an older copy of the plugin than is installed now.
  repo      said once per repository: the brief's lane block (worktree:) is in another repository than this
            conversation's project, whose hooks and deny rules still govern every command there, its commits too.

A builder is lean-dev-flow:implementer or lean-dev-flow:lead, or an agent from elsewhere whose brief holds a lane block
(branch: lane-...): it will write code. Reviewers, fixers, the retro agent and agents that only read are never refused
for usage or context: they finish work that is already paid for, or write no code.
LEAN_DEV_FLOW_DISPATCH=off turns it off; LEAN_DEV_FLOW_USAGE=75,90 and LEAN_DEV_FLOW_CONTEXT_STOP=300000 set the numbers.
Anything unexpected means it says nothing; it never fails."""
import hashlib, json, os, re, subprocess, sys, tempfile, time

CONFIG = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
LEAD = "lean-dev-flow:lead"
TAIL = 2_000_000          # bytes read from the end of the transcript; one line can be an image
KEYS = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")


def size_now(path, agent=False):
    """Tokens the last reply was given: of the main conversation, or with agent=True of the agent whose own transcript
    this is (all its lines are marked isSidechain). None if not found. The transcript is an internal format."""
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
        if d.get("type") != "assistant" or (d.get("isSidechain") and not agent) or not isinstance(msg, dict):
            continue
        n = sum((msg.get("usage") or {}).get(k) or 0 for k in KEYS)
        if n:                            # replies made up locally (an API error) have zeros
            return n
    return None


def own_transcript(call):
    """(path, agent) of the caller's own transcript. An agent's is <session transcript without .jsonl>/subagents/
    agent-<agent_id>.jsonl (seen on disk); a path that already names that file is used as it is."""
    path, agent = call["transcript_path"], call.get("agent_id")
    if not agent:
        return path, False
    name = "agent-%s.jsonl" % re.sub(r"[^\w-]", "", str(agent))
    if os.path.basename(path) == name:
        return path, True
    return os.path.join(os.path.splitext(path)[0], "subagents", name), True


def usage():
    """Highest used percentage of a window that has not reset, or None."""
    try:
        with open(os.path.join(CONFIG, "lean-dev-flow-usage.json")) as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None
    now, best = time.time(), None
    for name in ("five_hour", "seven_day"):
        w = d.get(name) or {}
        if isinstance(w.get("used_percentage"), (int, float)) and (w.get("resets_at") or 0) > now:
            best = max(best or 0, w["used_percentage"])
    return best


def applies(copy, cwd):
    """Whether an install is used here: user scope, or a project scope for this folder (the same rule as the hooks.json launcher)."""
    q = (copy.get("projectPath") or "").rstrip(os.sep)
    return not q or cwd == q or cwd.startswith(q + os.sep)


def versions(cwd):
    """(loaded, installed) of this plugin when an install that applies here is newer, else None."""
    own = os.path.realpath(os.environ["CLAUDE_PLUGIN_ROOT"])
    with open(os.path.join(own, ".claude-plugin", "plugin.json"), encoding="utf-8") as f:
        me = json.load(f)
    with open(os.path.join(CONFIG, "plugins", "installed_plugins.json"), encoding="utf-8") as f:
        every = json.load(f).get("plugins") or {}
    number = lambda v: [int(x) for x in re.findall(r"\d+", str(v or ""))]
    newest = max((c["version"] for key, copies in every.items() if key.split("@")[0] == me["name"] for c in copies
                  if c.get("version") and os.path.realpath(c.get("installPath", "")) != own and applies(c, cwd)),
                 key=number, default=None)
    return (me.get("version"), newest) if newest and number(newest) > number(me.get("version")) else None


def once(session, what):
    mark = os.path.join(tempfile.gettempdir(), "lean-dev-flow-said-%d-%s-%s" % (
        os.getuid() if hasattr(os, "getuid") else 0, re.sub(r"[^\w-]", "", session), what))
    try:   # O_EXCL: of two calls at the same moment only one says it
        os.close(os.open(mark, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600))
    except FileExistsError:
        return False
    return True


def common_dir(folder):
    """The repository folder <folder> belongs to (git rev-parse --git-common-dir, absolute and real), or None."""
    if not folder or not os.path.isdir(folder):
        return None
    r = subprocess.run(["git", "-C", folder, "rev-parse", "--git-common-dir"], capture_output=True, text=True, timeout=5,
                       stdin=subprocess.DEVNULL, env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")})
    out = r.stdout.strip()
    return os.path.realpath(os.path.join(folder, out)) if r.returncode == 0 and out else None


def other_repo(brief, call):
    """The repository of the lane block's worktree when it is not this conversation's project, else None. The project
    is CLAUDE_PROJECT_DIR (set for hooks), else the call's cwd; nothing found or git failing means None: never a guess."""
    m = re.search(r"(?m)^\s*worktree:[ \t]+(\S.*?)\s*$", brief)
    if not m:
        return None
    here = common_dir(os.environ.get("CLAUDE_PROJECT_DIR") or call.get("cwd"))
    there = common_dir(m.group(1)) if here else None
    return there if there and there != here else None


def main():
    if os.environ.get("LEAN_DEV_FLOW_DISPATCH", "").strip().lower() in ("off", "0", "false", "no"):
        return
    call = json.load(sys.stdin)
    if call.get("agent_id") and call.get("agent_type") != LEAD or call.get("tool_name") != "Agent":
        return
    args = call.get("tool_input") or {}
    kind, brief, session = args.get("subagent_type") or "", args.get("prompt") or "", str(call.get("session_id"))
    ours = kind.startswith("lean-dev-flow:")
    builds = kind.endswith((":implementer", ":lead")) or not ours and bool(re.search(r"branch:\s+lane-", brief))
    warn, stop = (float(x) for x in (os.environ.get("LEAN_DEV_FLOW_USAGE") or "75,90").split(","))
    deny, say = [], []

    used = usage()
    if used is not None and used >= stop and builds:
        deny.append("額度已用 %d%%：不再派新的實作代理（做到一半被切斷比等重置更貴）。讓進行中的做完並提交，跑 `lane.sh status`，告訴使用者重置後接著做。" % used)
    elif used is not None and used >= warn and once(session, "usage"):
        say.append("額度已用 %d%%：剩下的工作排優先順序，先問使用者要不要等重置；到 %d%% 會擋下新的實作代理。" % (used, stop))
    try:
        size = size_now(*own_transcript(call))
    except Exception:
        size = None
    limit = int(os.environ.get("LEAN_DEV_FLOW_CONTEXT_STOP") or 300_000)
    if size and size >= limit and builds:
        deny.append("這段對話已有約 %dk token：不再從這裡派新的實作代理。等進行中的交回、合併，跑 `lane.sh status`，把它印的檔案路徑給使用者，請他開新對話接著做。" % (size // 1000))
    if ours and not re.search(r"(?m)^\s*report:\s+\S+", brief):
        deny.append("簡報沒有 `lane.sh new`（實作、修正）或 `lane.sh review`（審查）印出的區塊：先跑它，把整個區塊貼進簡報，代理才知道在哪裡做、報告寫到哪裡。")
    try:
        v = versions(os.path.realpath(call.get("cwd") or os.getcwd()))
        if v and once(session, "version"):
            say.append("這段對話載入的 lean-dev-flow 是 %s，已安裝的是 %s：新的代理定義和腳本在這段對話用不到。到交付點請使用者打 /reload-plugins 或重開 Claude Code（/clear 不會重新載入）。" % v)
    except Exception:
        pass
    try:
        repo = other_repo(brief, call)
        if repo and once(session, "repo-" + hashlib.sha1(repo.encode()).hexdigest()[:16]):
            say.append("工作在另一個 repo：這段對話的專案設定（hook、deny）會管所有指令，包括那個 repo 的 commit；確認它放行，或在那個 repo 開對話。（worktree 屬於 %s）" % repo)
    except Exception:
        pass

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
    try:
        import hook_log   # next to this file: counts what the hook did
    except Exception:
        hook_log = None
    if hook_log:
        hook_log.run("dispatch_guard", main)
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
