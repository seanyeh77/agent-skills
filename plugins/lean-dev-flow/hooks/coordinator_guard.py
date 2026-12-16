#!/usr/bin/env python3
"""PreToolUse hook (Edit, Write, NotebookEdit, Bash) for the main conversation only. While lanes of the repository exist
(lane.sh new made them, lane.sh rm has not removed them all), the coordinator does not change program files, does not
merge by hand and does not edit with `sed -i`. Its one-line changes skip the type check and the review, and every manual
merge is context the conversation keeps paying for: lane.sh merge checks the review and undoes a conflict, an agent
resolves it in its own lane. Calls made inside agents (agent_id is set) are never touched.

Lets through: documents (.md, .mdx, .txt, .rst), files outside the checkout and outside the lanes' worktrees (reports,
reviews, state), `git merge --ff-only` and `git merge --abort`. LEAN_DEV_FLOW_COORDINATOR=off turns it off.
Anything unexpected means it says nothing; it never fails a tool call."""
import glob, json, os, re, subprocess, sys

DOCS = (".md", ".mdx", ".txt", ".rst")
MARK = "lean-dev-flow-lanes"   # lane.sh new writes the lanes folder into this file in the git folder
GIT_MERGE = re.compile(r"\bgit\s+(?:(?:-[Cc]\s+(?:'[^']*'|\"[^\"]*\"|\S+)|--?[\w-]+(?:=\S+)?)\s+)*merge(?![\w-])")
SED_I = re.compile(r"(?:^|[\s;&|(])sed\s(?:[^|;&\n]*\s)?(?:-[A-Za-z]*i|--in-place)")
TAIL = "（lean-dev-flow：還有 lane 時才擋，都 lane.sh rm 之後不再擋；關閉：LEAN_DEV_FLOW_COORDINATOR=off）"


def lanes(start):
    """(top of the checkout, [lane worktrees]) for the repository holding start, when it has at least one lane."""
    while start and not os.path.isdir(start):
        start = os.path.dirname(start)
    if not start:
        return None
    r = subprocess.run(["git", "-C", start, "rev-parse", "--path-format=absolute", "--git-common-dir", "--show-toplevel"],
                       capture_output=True, text=True, timeout=2)
    if r.returncode:
        return None
    common, top = (r.stdout.splitlines() + ["", ""])[:2]
    try:
        with open(os.path.join(common, MARK)) as f:
            root = f.read().strip()
    except OSError:
        return None
    trees = [os.path.realpath(t) for t in glob.glob(os.path.join(glob.escape(root), "*", "tree"))] if root else []
    return (os.path.realpath(top), trees) if trees and top else None


def under(path, folder):
    return path == folder or path.startswith(folder + os.sep)


def refuse(tool, args, cwd):
    if tool == "Bash":
        command = args.get("command") or ""
        if not lanes(cwd):
            return None
        for part in re.split(r"&&|\|\||[;|\n]", command):
            if GIT_MERGE.search(part) and not re.search(r"\s--(?:ff-only|abort)\b", part):
                return "手動合併改用 `lane.sh merge 名稱…`：它只合審查寫「擋合併 0」的提交，衝突時自動退回。衝突交給代理在它自己的 lane 解。"
        if SED_I.search(command):
            return "`sed -i` 直接改檔，跳過了型別檢查、測試與審查：派修正代理（一兩行也一樣），或寫進下一個代理的簡報。"
        return None
    if tool not in ("Edit", "Write", "NotebookEdit"):
        return None
    path = args.get("file_path") or args.get("notebook_path") or ""
    if not path:
        return None
    path = os.path.realpath(os.path.join(cwd, path))     # an absolute path stays as it is
    if path.lower().endswith(DOCS):
        return None
    found = lanes(cwd) or lanes(os.path.dirname(path))
    if not found:
        return None
    top, trees = found
    if not any(under(path, folder) for folder in [top] + trees):
        return None
    return "還有 lane 在進行時，協調者不改程式檔：派修正代理（一兩行也一樣），它會跑型別檢查與測試，改動也會被審。文件（.md）可以直接改。"


def main():
    if os.environ.get("LEAN_DEV_FLOW_COORDINATOR", "").strip().lower() in ("off", "0", "false", "no"):
        return
    call = json.load(sys.stdin)
    if not isinstance(call, dict) or call.get("agent_id"):
        return
    why = refuse(call.get("tool_name"), call.get("tool_input") or {}, call.get("cwd") or os.getcwd())
    if why:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                 "permissionDecisionReason": why + TAIL}}, ensure_ascii=False))


if __name__ == "__main__":
    try:
        import hook_log   # next to this file: counts what the hook did
    except Exception:
        hook_log = None
    if hook_log:
        hook_log.run("coordinator_guard", main)
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
