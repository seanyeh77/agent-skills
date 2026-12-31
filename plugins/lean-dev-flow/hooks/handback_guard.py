#!/usr/bin/env python3
"""PreToolUse hook on SubagentHandback: an agent of this plugin hands back at most 1500 characters and names a report file that exists and is
not in a temp folder (the first one called report* or review*, else the first one). The report of an implementer or reviewer answers every
fixed question of shared/failure-questions.md behind its number; one line may answer several: "4–7. …", "1. … 2. …". When the report's folder
(the lane) holds a file named decisions (lane.sh new writes it: one decision file per line), the report names every one of those files (its
file name). A reviewer's report (<lane>/review-<12 characters of the commit>.md) starts with three lines in this order: 擋合併 N, 應修 N,
小問題 N (a colon after the label is fine), which `lane.sh merge` reads.
Refuses the hand-back otherwise, twice at most per agent, then lets it through: Claude Code ends an agent whose
hand-back is refused a fourth time, and a report that arrives is worth more than none.
When it passes, the hand-back is kept next to the report (handback.md), so that `lane.sh status` can show it; only when
the report is inside the lanes folder that `lane.sh new` registered for the repository the call runs in, and never through
a link, since the path comes from the agent.

LEAN_DEV_FLOW_HANDBACK=off turns it off. Anything unexpected means it lets the hand-back through; it never fails.
SubagentHandback only exists in auto mode; in other modes agents answer in text and this hook does not run."""
import contextlib, json, os, re, subprocess, sys, tempfile

CHARS, TRIES = 1500, 2
ASKED = ("implementer", "reviewer")   # the agents that carry the fixed questions
PATH = re.compile(r"(~?/[^\s`'\"，。；）)]+\.md)")
ANSWER = re.compile(r"(?:^\s*(?:[-*>#]+\s*)?(?:\*\*)?|(?<=[。；;])\s*)(?:第\s*)?(\d{1,2}(?:\s*[-–—~～、,，/]\s*\d{1,2})*)\s*(?:\*\*)?\s*[.、．:：)）題（]")
FIRST = [re.compile(r"^%s\s*[:：]?\s*\d+\s*$" % k) for k in ("擋合併", "應修", "小問題")]   # lane.sh merge reads them
QUESTIONS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "shared", "failure-questions.md")


def question_count():
    """How many fixed questions the agents carry; None when the list cannot be read (then answers are not checked)."""
    with contextlib.suppress(OSError), open(QUESTIONS, encoding="utf-8") as f:
        return max((int(m[1]) for m in (re.match(r"(\d+)\.\s", l) for l in f) if m), default=None)


def numbers(group):
    """The questions that "3", "2、4/8" or "4–7" names"""
    return {i for part in re.split(r"[、,，/]", group) for e in [re.findall(r"\d+", part)] for i in range(int(e[0]), int(e[-1]) + 1)}


def in_temp(path):
    real = os.path.realpath(path)
    return any(real.startswith(os.path.realpath(t) + os.sep) for t in {tempfile.gettempdir(), "/tmp", "/var/tmp"})


def lanes_root(cwd):
    """The lanes folder lane.sh new registered in the git folder of cwd's repository; None when there is none."""
    r = subprocess.run(["git", "-C", cwd, "rev-parse", "--path-format=absolute", "--git-common-dir"], capture_output=True, text=True, timeout=3)
    if r.returncode:
        return None
    with contextlib.suppress(OSError), open(os.path.join(r.stdout.strip(), "lean-dev-flow-lanes"), encoding="utf-8") as f:
        root = f.read().strip()
        return os.path.realpath(root) if root else None


def keep(report, text, cwd):
    folder = os.path.dirname(os.path.abspath(report))
    root = lanes_root(cwd)
    if not root or os.path.islink(folder) or not os.path.realpath(folder).startswith(root + os.sep):
        return
    # A new file renamed over handback.md: an existing name there (a link, a hard link) is replaced, never written through.
    fd, tmp = tempfile.mkstemp(prefix=".handback-", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text.rstrip() + "\n")
        os.replace(tmp, os.path.join(folder, "handback.md"))
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def decisions(report):
    """File names of the decision files listed in decisions next to the report; [] when there is no such file."""
    with contextlib.suppress(OSError), open(os.path.join(os.path.dirname(report), "decisions"), encoding="utf-8", errors="replace") as f:
        return [os.path.basename(l.strip()) for l in f if l.strip()]
    return []                            # none, or unreadable: the other checks still run


def problems(role, text):
    out = []
    if len(text) > CHARS:
        out.append("交回 %d 字，上限 %d 字：其餘寫進報告檔。" % (len(text), CHARS))
    found = [p for p in map(os.path.expanduser, PATH.findall(text)) if os.path.isfile(p) and os.path.getsize(p)]
    if not found:
        return out + ["沒有寫出一個存在且有內容的報告檔路徑（.md，絕對路徑）。"], None
    report = next((p for p in found if os.path.basename(p).startswith(("report", "review"))), found[0])   # not a plan it mentions first
    if in_temp(report):
        out.append("報告檔在暫存目錄（%s），對話一斷就可能沒了：寫到簡報給的路徑（lane 目錄）。" % os.path.dirname(report))
    with open(report, encoding="utf-8", errors="replace") as f:
        body = f.read()
    head = body.splitlines()[:3]
    if role == "reviewer" and not (len(head) == 3 and all(p.match(l.strip()) for p, l in zip(FIRST, head))):
        out.append("審查報告檔前三行要各一行、依序是「擋合併 N」「應修 N」「小問題 N」（lane.sh merge 讀它們）。")
    if missed := [name for name in decisions(report) if name not in body]:
        out.append("報告檔沒有提到這些決定檔：%s（簡報的 decisions 行；每件寫檔名、做了沒有、為什麼）。" % "、".join(missed))
    if n := question_count() if role in ASKED else None:
        answered = {i for l in body.splitlines() for m in ANSWER.finditer(l) for i in numbers(m[1])}
        if missing := [str(i) for i in range(1, n + 1) if i not in answered]:
            out.append("報告檔沒有逐題回答固定題第 %s 題（以題號開頭：測試的檔案與名稱，或不適用的原因；原因相同的可以合寫，例如「4–7. 不適用：…」）。" % "、".join(missing))
    return out, report


def main():
    call = json.load(sys.stdin)
    kind = call.get("agent_type")
    if call.get("tool_name") != "SubagentHandback" or not isinstance(kind, str) or not kind.startswith("lean-dev-flow:"):
        return
    text = (call.get("tool_input") or {}).get("message") or ""
    bad, report = problems(kind.split(":", 1)[1], text)
    mark = os.path.join(tempfile.gettempdir(), "lean-dev-flow-handback-%d-%s" % (os.getuid() if hasattr(os, "getuid") else 0, re.sub(r"[^\w-]", "", str(call.get("agent_id")))))
    tried = 0
    with contextlib.suppress(OSError, ValueError), open(mark) as f:
        tried = int(f.read() or 0)
    if bad and tried < TRIES:
        fd = os.open(mark, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(str(tried + 1))
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
              "permissionDecisionReason": "交回被退回（lean-dev-flow，第 %d 次，最多 %d 次）：" % (tried + 1, TRIES) + "".join(bad) + "改好後再交回一次。"}}, ensure_ascii=False))
        return
    if report and isinstance(call.get("cwd"), str):
        keep(report, text, call["cwd"])


if __name__ == "__main__":
    import hook_log   # next to this file: runs main, counts what the hook did, exits 0
    hook_log.run("handback_guard", main, "LEAN_DEV_FLOW_HANDBACK")
