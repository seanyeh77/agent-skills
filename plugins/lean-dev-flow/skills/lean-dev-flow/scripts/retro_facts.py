#!/usr/bin/env python3
"""The facts file for the review after a delivery (references/maintain.md), written by a script so that the coordinator
only adds its own observations. lane.sh retro runs it.

    retro_facts.py --out FILE [--since ISO|@SECONDS] [--transcript JSONL] [--lanes DIR...]... [--log FILE]

Sections:
  1. the figures of session_stats.py (it is called, not rewritten)
  2. per hook, how often it refused or reminded (the hook log of hooks/hook_log.py), and the first 200 characters of each
     refused call, found in the transcript and the transcripts of its agents
  3. per lane: the first 8 lines of report.md, the first three lines of each review, unreviewed.log, files that three or
     more commits changed. Lanes removed by lane.sh rm are read from <lanes>/archive/<name>-<time>/. Only lanes with
     a file (or a commit) newer than --since are listed; the others are counted.
  4. suggestions of earlier reviews marked 採用 but not 已落實於 (the table in the project's dev-flow-log.md)
  5. an empty section for the coordinator's observations, at most 15 lines
A section it cannot read says 沒有資料 and why; the script still writes the file and exits 0.
--transcript: default the newest transcript of the current directory's project, as session_stats.py does.
--lanes: default the lanes folder that lane.sh registered in this repository, else the folder above --out when that is
<lanes>/retro/. More than one: the first is always shown, each other one only when something in it moved since --since
(lane.sh retro gives the lanes folders of the other repositories this way). --log: default the first dev-flow-log.md that
git tracks here. --since: local time unless it names a zone; @SECONDS is seconds since the epoch (what lane.sh writes).
Read-only except for --out; stays on this machine.
"""
import argparse, collections, datetime as D, glob, json, os, re, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.normpath(os.path.join(HERE, "..", "..", ".."))
REFUSED = re.compile(r"^(?:Error: )?(PreToolUse|PostToolUse):(\S+) hook error: ")
SHOWN = 200          # characters of a refused call
LISTED = 60          # refused calls listed at most


def no_data(why):
    return "沒有資料：%s\n" % why


def stamp(s):
    """Seconds since the epoch; a time without a zone is local, like session_stats.py."""
    return D.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def default_transcript():
    here = os.path.expanduser("~/.claude/projects/" + re.sub(r"[^A-Za-z0-9]", "-", os.getcwd()))
    found = glob.glob(here + "/*.jsonl")
    return max(found, key=os.path.getmtime) if found else None


def stats(a):
    cmd = [sys.executable, os.path.join(HERE, "session_stats.py")]
    cmd += [a.transcript] if a.transcript else []
    cmd += ["--since", a.since] if a.since else []
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.TimeoutExpired) as e:
        return no_data("session_stats.py did not finish: %s" % e)
    if r.returncode != 0:
        last = (r.stderr.strip().splitlines() or ["no message"])[-1]
        return no_data("session_stats.py exit %d: %s" % (r.returncode, last))
    return "```\n%s\n```\n" % r.stdout.rstrip()


def log_path():
    sys.path.insert(0, os.path.join(PLUGIN, "hooks"))
    try:
        import hook_log
        return hook_log.path()
    finally:
        sys.path.pop(0)


def text_of(content):
    if isinstance(content, list):
        return " ".join(c.get("text", "") for c in content if isinstance(c, dict))
    return str(content or "")


def shown(args):
    """What the refused call held, in one line."""
    if isinstance(args, dict) and isinstance(args.get("file_path"), str):
        args = "%s: %s" % (args["file_path"], args.get("content") or args.get("new_string") or "")
    elif isinstance(args, dict):
        args = next((args[k] for k in ("command", "prompt", "message") if isinstance(args.get(k), str)),
                    json.dumps(args, ensure_ascii=False))
    return re.sub(r"\s+", " ", str(args)).strip()[:SHOWN]


def refusals(transcript, since):
    """(time, hook event and tool, first 200 characters of the call, first words of the reason) per refused call."""
    files = [transcript] + sorted(glob.glob(os.path.join(transcript[:-len(".jsonl")], "subagents", "*.jsonl")))
    found = []
    for path in files:
        calls = {}
        with open(path, errors="replace") as f:
            for line in f:
                try:
                    d = json.loads(line)
                    t = stamp(d["timestamp"])
                except (ValueError, KeyError, TypeError, AttributeError):
                    continue
                if not isinstance(d, dict):
                    continue
                content = (d.get("message") or {}).get("content")
                for b in content if isinstance(content, list) else []:
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "tool_use":
                        calls[b.get("id")] = (b.get("name"), b.get("input"))
                    elif b.get("type") == "tool_result" and t >= since:
                        m = REFUSED.match(text_of(b.get("content")))
                        if m:
                            name, args = calls.get(b.get("tool_use_id"), (m[2], None))
                            why = text_of(b.get("content"))[m.end():m.end() + 40]
                            found.append((t, "%s %s" % (m[1], name), shown(args) if args is not None else "(呼叫不在紀錄裡)", why))
                att = d.get("attachment") or {}
                if att.get("type") == "hook_blocking_error" and t >= since:
                    why = text_of((att.get("blockingError") or {}).get("blockingError") if isinstance(att.get("blockingError"), dict)
                                  else att.get("blockingError"))
                    found.append((t, att.get("hookName") or "Stop", "(退回的是回答本身，紀錄裡沒有)", why[:40]))
    return sorted(found)


def hooks(a, since):
    out = ""
    try:
        p = log_path()
    except Exception as e:   # noqa: BLE001 - any failure is reported, never hidden
        p, out = None, no_data("hooks/hook_log.py not readable: %s" % e)
    session = os.path.basename(a.transcript)[:-len(".jsonl")] if a.transcript else None
    if not out and not p:
        out = no_data("LEAN_DEV_FLOW_LOG turns the hook log off")
    elif not out and not os.path.isfile(p):
        out = no_data("no hook log at %s" % p)
    elif not out:
        counts, skipped = collections.defaultdict(collections.Counter), 0
        with open(p, encoding="utf-8", errors="replace") as f:
            for line in f:
                parts = line.split()
                try:
                    t = stamp(parts[0])
                except (IndexError, ValueError):
                    skipped += 1
                    continue
                if len(parts) < 4 or t < since or (session and parts[3] != session):
                    continue
                counts[parts[1]][parts[2]] += 1
        if counts:
            out = "| hook | 擋（deny） | 退回（block） | 提醒（say） |\n|---|---|---|---|\n" + "".join(
                "| %s | %d | %d | %d |\n" % (h, c["deny"], c["block"], c["say"]) for h, c in sorted(counts.items()))
        else:
            out = no_data("the hook log has no line for %s" % ("session " + session if session else "this time"))
        if skipped:
            out += "\n%d lines of the log were not readable and are not counted.\n" % skipped
    out += "\n被擋的呼叫（前 %d 字；任何 hook，含專案自己的）：\n\n" % SHOWN
    if not a.transcript:
        return out + no_data("no transcript (--transcript, or none for this folder)")
    try:
        found = refusals(a.transcript, since)
    except OSError as e:
        return out + no_data("transcript not readable: %s" % e)
    if not found:
        return out + "沒有被擋的呼叫。\n"
    rows = ["- %s %s：%s ←「%s」" % (D.datetime.fromtimestamp(t).strftime("%m-%d %H:%M"), what, call, why.strip())
            for t, what, call, why in found[:LISTED]]
    more = ["- 另有 %d 次沒列出" % (len(found) - LISTED)] if len(found) > LISTED else []
    return out + "\n".join(rows + more) + "\n"


def git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True)


def lanes_root(a):
    r = git("rev-parse", "--git-common-dir")
    if r.returncode == 0:
        f = os.path.join(r.stdout.strip(), "lean-dev-flow-lanes")
        if os.path.isfile(f):
            with open(f) as fh:
                return fh.read().strip()
    up = os.path.dirname(os.path.abspath(a.out))
    return os.path.dirname(up) if os.path.basename(up) == "retro" else None


def head(path, n):
    with open(path, encoding="utf-8", errors="replace") as f:
        return [line.rstrip("\n") for _, line in zip(range(n), f)]


def moved(d):
    """The newest time something happened in lane folder d: its own files, and its last commit after its base (the base
    is not the lane's work: a lane without a commit counts by its files)."""
    times = [os.path.getmtime(e.path) for e in os.scandir(d) if e.is_file(follow_symlinks=False)]
    tree = os.path.join(d, "tree")
    try:
        with open(os.path.join(d, "base")) as f:
            base = f.read().strip()
    except OSError:
        base = ""
    if os.path.isdir(tree):
        r = git("-C", tree, "log", "-1", "--format=%ct", *(["%s..HEAD" % base] if base else []))
        if r.returncode == 0 and r.stdout.strip().isdigit():
            times.append(float(r.stdout.strip()))
    return max(times, default=float("-inf"))


def lane(d, title):
    out = ["### %s" % title, ""]
    report = os.path.join(d, "report.md")
    if not os.path.isfile(report):
        out.append("報告：沒有資料：no report.md")
    elif not os.path.getsize(report):
        out.append("報告：沒有資料：report.md is empty")
    else:
        out += ["報告前 8 行：", "", "```"] + head(report, 8) + ["```"]
    reviews = sorted(glob.glob(os.path.join(d, "review-*.md")), key=os.path.getmtime)
    out += ["審查：" + ("沒有審查檔" if not reviews else "")]
    out += ["- %s：%s" % (os.path.basename(r), " / ".join(head(r, 3))) for r in reviews]
    tree = os.path.join(d, "tree")
    try:
        with open(os.path.join(d, "base")) as f:
            base = f.read().strip()
    except OSError:
        base = ""
    if not os.path.isdir(tree):
        out.append("3 次以上 commit 的檔：沒有資料：the worktree is removed")
    else:
        r = git("-C", tree, "log", "--format=tformat:@", "--name-only", "%s..HEAD" % base)
        if r.returncode != 0:
            out.append("3 次以上 commit 的檔：沒有資料：git log: %s" % (r.stderr.strip().splitlines() or ["?"])[-1])
        else:
            n = collections.Counter(x for x in r.stdout.splitlines() if x and x != "@")
            many = ["%s（%d）" % (f, c) for f, c in sorted(n.items(), key=lambda x: (-x[1], x[0])) if c >= 3]
            out.append("3 次以上 commit 的檔：" + ("、".join(many) or "沒有"))
    return "\n".join(out) + "\n"


ARCHIVED = re.compile(r"^(.+)-(\d{8}-\d{6})(?:-\d+)?$")   # <name>-<YYYYmmdd-HHMMSS>, as lane.sh rm names it


def one_root(root, since, first):
    """The lanes of one lanes folder; None for a folder that is not the first and has nothing since --since."""
    if not os.path.isdir(root):
        return no_data("lanes folder %s does not exist" % root) if first else None
    found = [(os.path.join(root, n), n) for n in sorted(os.listdir(root)) if os.path.isfile(os.path.join(root, n, "base"))]
    arch = os.path.join(root, "archive")
    if os.path.isdir(arch):
        for n in sorted(os.listdir(arch)):
            m = ARCHIVED.match(n)
            if os.path.isdir(os.path.join(arch, n)):
                found.append((os.path.join(arch, n), "%s（已刪除，歸檔於 archive/%s）" % (m[1] if m else n, n)))
    shown = [(d, t) for d, t in found if moved(d) >= since]
    old = len(found) - len(shown)
    kept = []
    log = os.path.join(root, "unreviewed.log")
    if os.path.isfile(log):
        for line in head(log, 10_000):
            try:
                if stamp(line.split()[0]) < since:
                    continue
            except (IndexError, ValueError):
                pass   # a line without a time is shown: better one too many than one hidden
            kept.append("- " + line)
    if not first and not shown and not kept:
        return None
    out = "lanes 資料夾：%s\n\n" % root
    out += "".join(lane(d, t) + "\n" for d, t in shown) if shown else no_data("no lane in %s%s" % (
        root, " moved since --since" if found else "")) + "\n"
    if old:
        out += "另有 %d 個 lane 在 --since 之前就沒有動靜，沒列出。\n\n" % old
    if not os.path.isfile(log):
        return out + "沒審就合（unreviewed.log）：沒有\n"
    return out + "沒審就合（unreviewed.log）：\n\n" + ("\n".join(kept) if kept else "沒有") + "\n"


def lanes(a, since):
    roots = [r for group in a.lanes for r in group] if a.lanes else [lanes_root(a)]
    if not roots[0]:
        return no_data("no lanes folder (--lanes, or lane.sh new in this repository first)")
    parts = []
    for i, r in enumerate(roots):
        try:
            parts.append(one_root(r, since, i == 0))
        except OSError as e:   # one folder that cannot be read must not hide the others; it is named, not skipped
            parts.append("lanes 資料夾：%s\n\n" % r + no_data("not readable: %s" % e))
    quiet = sum(p is None for p in parts)
    more = "\n其他 %d 個 lanes 資料夾在 --since 之後沒有動靜，沒列出。\n" % quiet if quiet else ""
    return "\n".join(p for p in parts if p is not None) + more


def cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def suggestions(a):
    path = a.log
    if not path:
        r = git("ls-files", "--full-name", "*dev-flow-log.md")
        top = git("rev-parse", "--show-toplevel")
        if r.returncode != 0 or top.returncode != 0:
            return no_data("not in a git repository and no --log")
        found = r.stdout.split()
        if not found:
            return no_data("git tracks no dev-flow-log.md here (references/maintain.md, step 4)")
        path = os.path.join(top.stdout.strip(), found[0])
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except OSError as e:
        return no_data("%s not readable: %s" % (path, e))
    open_, heading, cols, tables = [], "", None, 0
    for line in lines:
        if line.startswith("#"):
            heading, cols = line.lstrip("#").strip(), None
        elif not line.strip().startswith("|"):
            cols = None
        elif cols is None:
            c = cells(line)
            if "建議" in c and "狀態" in c:
                cols, tables = (c.index("建議"), c.index("狀態")), tables + 1
            else:
                cols = False
        elif cols and not re.fullmatch(r"[\s|:-]+", line):
            c = cells(line)
            if len(c) > max(cols) and c[cols[1]].startswith("採用"):
                open_.append("- %s（%s）" % (c[cols[0]], heading or "沒有標題"))
    if not tables:
        return no_data("%s has no table with the columns 建議 and 狀態" % path)
    return ("採用但未落實（%s）：\n\n" % path) + ("\n".join(open_) if open_ else "沒有") + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True)
    ap.add_argument("--since")
    ap.add_argument("--transcript")
    ap.add_argument("--lanes", action="append", nargs="+")
    ap.add_argument("--log")
    a = ap.parse_args()
    try:
        if a.since and a.since.startswith("@"):   # seconds since the epoch, as lane.sh keeps them; session_stats.py wants ISO
            a.since = D.datetime.fromtimestamp(float(a.since[1:])).astimezone().isoformat(timespec="seconds")
        since = stamp(a.since) if a.since else float("-inf")
    except (ValueError, OverflowError, OSError):
        sys.exit("--since %s: not a time like 2026-01-31T14:00 or @1767225600" % a.since)
    a.transcript = a.transcript or default_transcript()
    parts = [("1. session_stats 的數字", lambda: stats(a)), ("2. hook 擋下與提醒", lambda: hooks(a, since)),
             ("3. 各 lane", lambda: lanes(a, since)), ("4. 上次建議的採用狀態", lambda: suggestions(a))]
    text = "# 回顧的事實\n\n產生：%s%s\n\n" % (D.datetime.now().strftime("%Y-%m-%d %H:%M"), "，自 " + a.since if a.since else "")
    for title, part in parts:
        try:
            body = part()
        except Exception as e:   # noqa: BLE001 - one unreadable section must not lose the others
            body = no_data("%s: %s" % (type(e).__name__, e))
        text += "## %s\n\n%s\n" % (title, body)
    text += "## 5. 協調者觀察\n\n<!-- 協調者補，最多 15 行：派回顧代理前寫好 -->\n"
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(a.out)), prefix=".facts.")   # two runs never share it
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.chmod(tmp, 0o644)
        os.replace(tmp, a.out)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    print(a.out)


if __name__ == "__main__":
    main()
