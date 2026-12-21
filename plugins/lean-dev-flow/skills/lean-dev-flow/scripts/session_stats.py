#!/usr/bin/env python3
"""Where the time of a Claude Code session went, for the row in dev-flow-log.md after a delivery (SKILL.md section 10).

    session_stats.py [TRANSCRIPT.jsonl] [--since 2026-01-31T14:00] [--until ...] [--tests REGEX] [--git BASE] [--tasks N]
    session_stats.py --lanes [FOLDER] [--since ...] [--until ...]

The first line names the version of the plugin that holds this script. Without a path: the newest transcript of the current directory's project. Times are local. Read-only, stays on this
machine. The transcript is an internal format that may change: figures that look wrong should be checked by hand.

Every second between the first and the last event belongs to exactly one group:
  tools        a foreground tool call is running
  model        the model is writing or thinking (everything that is left)
  background   the turn has ended and the next thing that happens is a background task or agent reporting back
  user         the turn has ended and the next thing that happens is a message from the user; split by
               whether the last thing said was a question
--git BASE, run inside the repository: files that three or more commits since BASE changed; agents that started after the
last commit (a review of the work, not a part of it) are left out.
The last line sums it up for the dev-flow log; --tasks N, the number of tasks of the plan, adds the cache read per task.
--lanes, run inside the repository, reads no transcript: per lane made in the time range, how long each step took, from
what lane.sh leaves in its folder (FOLDER, else the one this repository's lanes are in; removed lanes are in archive/):
  write    from when the lane was made (the time of its file base) to the first commit that was reviewed
  review   from each commit reviewed to its review file
  fix      from each review file to the next commit reviewed, or to the commit merged when nobody reviewed it again
  wait     from the last of these to the start of the merge that took the lane (failed merges are in here, and named)
  merge    that run of lane.sh merge, as merges.log says: the set-up, the check, every lane merged with it
"""
import argparse, collections, datetime as D, glob, json, os, re, subprocess, sys

ASKED = re.compile(r"[?？][\s*_）)」]*$")
BIG = 150_000          # tokens; the first size at which the plugin's hook speaks
AUTO = re.compile(r"<task-notification>|\[SYSTEM NOTIFICATION|Another Claude session sent|<agent-message")
KEYS = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")


def when(s):
    return D.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def load(path):
    with open(path, errors="replace") as f:
        for line in f:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if isinstance(d, dict) and d.get("timestamp"):
                yield when(d["timestamp"]), d


def union(spans):
    total, end = 0.0, float("-inf")
    for a, b in sorted(spans):
        total += max(0.0, b - max(a, end))
        end = max(end, b)
    return total


def commits(base):
    """(time of the last commit, {file: commits that changed it}) since BASE, or None."""
    r = subprocess.run(["git", "log", "--no-merges", "--format=%x00%ct", "--name-only", base + "..HEAD"], capture_output=True, text=True)
    if r.returncode or not r.stdout.strip():
        print("--git %s: %s" % (base, r.stderr.strip().split("\n")[0] or "no commits"))
        return None
    parts = [c.strip().split("\n") for c in r.stdout.split("\0") if c.strip()]
    return max(int(p[0]) for p in parts), collections.Counter(f for p in parts for f in set(p[1:]) if f)


def mins(s):
    return "%d:%02d" % divmod(int(round(s)), 60)


def agent(path, since, until, tests):
    """One subagent's transcript: the spans it worked in (a hand-back ends one, the next message starts another), its
    context, and how often a wait outlived the prompt cache, so that the whole context was paid for again."""
    spans, start, last, seen, sizes, written, again, again_tokens, ran, handed, cached = [], None, None, set(), [], {}, 0, 0, 0, set(), {}
    for t, d in load(path):
        msg = d.get("message") or {}
        content = msg.get("content")
        if not since <= t <= until or d.get("type") not in ("user", "assistant") or not isinstance(content, (str, list)):
            continue
        if isinstance(content, list) and content and all(b.get("tool_use_id") in handed for b in content):
            continue                              # the answer to its own hand-back: no new work
        start, last = t if start is None else start, t
        u = msg.get("usage") or {}
        if d["type"] == "assistant" and u:
            written[msg.get("id")] = u.get("output_tokens") or 0     # one row per block: the last one has the sum
            cached[msg.get("id")] = u.get("cache_read_input_tokens") or 0
        if d["type"] == "assistant" and u and msg.get("id") not in seen:
            seen.add(msg.get("id"))
            read, new = u.get("cache_read_input_tokens") or 0, u.get("cache_creation_input_tokens") or 0
            if sizes and new >= 20_000 and read < sizes[-1] / 2:
                again, again_tokens = again + 1, again_tokens + new
            sizes.append(sum(u.get(k) or 0 for k in KEYS))
        for b in content if isinstance(content, list) else []:
            if b.get("type") == "tool_use":
                ran += bool(re.search(tests, (b.get("input") or {}).get("command") or ""))
                if b.get("name") == "SubagentHandback":
                    handed.add(b.get("id"))
                    spans.append((start, t))
                    start = None
    if start is not None:
        spans.append((start, last))
    name = ""
    try:
        with open(path[:-len(".jsonl")] + ".meta.json") as f:
            name = json.load(f).get("description") or ""
    except (OSError, ValueError):
        pass
    return dict(id=os.path.basename(path)[len("agent-"):-len(".jsonl")], name=name, spans=spans, sizes=sizes or [0],
                written=sum(written.values()), cached=sum(cached.values()), again=again, again_tokens=again_tokens, tests=ran)


def lanes(root, since, until):
    def made(sha):   # when the commit was made, or None: a lane that was never merged is gone with its commits
        r = subprocess.run(["git", "show", "-s", "--format=%ct", sha + "^{commit}"], capture_output=True, text=True)
        return int(r.stdout) if r.returncode == 0 and r.stdout.strip() else None
    log = os.path.join(root, "merges.log")
    log = [x for x in map(str.split, open(log, encoding="utf-8") if os.path.isfile(log) else []) if len(x) >= 4]
    took = lambda x: int(x[:-1]) if re.fullmatch(r"\d+s", x) else 0      # a line of an older lane.sh has no seconds
    sums, failed = collections.Counter(), {(x[0], x[2]) for x in log if x[1] == "failed" and since <= when(x[0]) <= until}
    print("lanes in %s (min:s; a merge of several lanes counts for each)\n  %-16s %7s %7s %7s %7s %7s" % (root, "lane", "write", "review", "fix", "wait", "merge"))
    for base in sorted(glob.glob(root + "/*/base") + glob.glob(root + "/archive/*/base"), key=os.path.getmtime):
        d, start = os.path.dirname(base), os.path.getmtime(base)
        name = os.path.basename(d) if os.path.dirname(d) == root else re.sub(r"-\d{8}-\d{6}(-\d+)?$", "", os.path.basename(d))
        if not since <= start <= until:
            continue
        reviews = sorted((os.path.getmtime(p), made(os.path.basename(p)[7:-3]), os.path.basename(p)[7:-3]) for p in glob.glob(d + "/review-*.md"))
        merge = next((x for x in log if x[1] != "failed" and x[2] == name and when(x[0]) >= start), None)
        steps = [(code, at) for at, code, _ in reviews if code]         # each commit reviewed, and when its review was written
        if merge and made(merge[3]) and merge[3] not in [r[2] for r in reviews[-1:]]:
            steps.append((made(merge[3]), made(merge[3])))               # merged with commits after the last review, or with none
        row, ready = collections.Counter(), start
        for i, (code, at) in enumerate(steps):
            row["fix" if i else "write"] += max(0, code - ready)
            row["review"] += at - code
            ready = at
        if merge and steps:
            row["merge"] = took(merge[-1])
            row["wait"] = max(0, when(merge[0]) - row["merge"] - ready)
        lost = [took(x[2]) for x in log if x[1] == "failed" and name in x[3:] and start <= when(x[0]) <= (when(merge[0]) if merge else until)]
        sums.update(row)
        print("  %-16s %7s %7s %7s %7s %7s  %d review(s)%s%s" % (name, *(mins(row[k]) for k in ("write", "review", "fix", "wait", "merge")), len(reviews),
              "" if merge else ", not merged", ", %d failed merge(s) %s" % (len(lost), mins(sum(lost))) if lost else ""))
    print("  %-16s %7s %7s %7s %7s %7s" % ("sum", *(mins(sums[k]) for k in ("write", "review", "fix", "wait", "merge"))))
    print("merges that left lanes out: %d, %s" % (len(failed), mins(sum(took(x) for _, x in failed))))
    old = [d for d in glob.glob(root + "/archive/*/") if not os.path.isfile(d + "base")]
    if old:
        print("not listed: %d removed lane(s) of an older lane.sh, which kept no time of when they were made" % len(old))
    print("These are the times of files: a review file changed later moves its lane's figures; a step that comes out below zero counts as 0:00.")


def version():
    """The version of the plugin this script belongs to: an old copy explains rules that the review finds missing."""
    try:
        here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", ".claude-plugin", "plugin.json")
        with open(here, encoding="utf-8") as f:
            return json.load(f)["version"]
    except (OSError, ValueError, KeyError, TypeError):
        return "unknown (no plugin.json next to this script)"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("path", nargs="?")
    ap.add_argument("--since", type=lambda s: D.datetime.fromisoformat(s).timestamp(), default=0)
    ap.add_argument("--until", type=lambda s: D.datetime.fromisoformat(s).timestamp(), default=float("inf"))
    ap.add_argument("--tests", default=r"\b(pytest|vitest|jest|unittest|manage\.py test|(pnpm|npm|yarn|go|cargo) (run )?test)\b|tests?/\S*run\S*\.sh"
                                    r"|(^|[;&|'\"]\s*|python3?\s+|bash\s+)(\S*/)?(check|smoke|run_tests)\.(py|sh)\b")
    ap.add_argument("--git", metavar="BASE")
    ap.add_argument("--tasks", type=int, metavar="N")
    ap.add_argument("--lanes", nargs="?", const="", metavar="FOLDER")
    a = ap.parse_args()
    print("lean-dev-flow %s (%s)" % (version(), os.path.abspath(__file__)))
    if a.lanes is not None:
        if not a.lanes:   # lane.sh new wrote where the lanes of this repository are
            git = subprocess.run(["git", "rev-parse", "--git-common-dir"], capture_output=True, text=True).stdout.strip()
            try:
                with open(os.path.join(git or ".", "lean-dev-flow-lanes")) as f:
                    a.lanes = f.read().strip()
            except OSError:
                sys.exit("--lanes: no lanes of this repository found; give the folder")
        return lanes(os.path.abspath(a.lanes), a.since, a.until)
    if not a.path:
        # Claude Code names the project folder after the path, every other character replaced by a dash.
        here = os.path.expanduser("~/.claude/projects/" + re.sub(r"[^A-Za-z0-9]", "-", os.getcwd()))
        found = glob.glob(here + "/*.jsonl")
        if not found:
            sys.exit("no transcripts in %s; give the path" % here)
        a.path = max(found, key=os.path.getmtime)

    calls, tools, errors, tests = {}, [], [], []
    out_tokens, sizes, cached, compactions = {}, {}, {}, 0
    wait = collections.Counter()
    first = last = None
    said, big_at = "", None
    side = os.sep + "subagents" + os.sep in os.path.abspath(a.path)     # a subagent's own transcript: every row is a sidechain
    for t, d in load(a.path):
        if (d.get("isSidechain") and not side) or not a.since <= t <= a.until:
            continue
        if d.get("isCompactSummary"):
            compactions += 1
            continue
        msg = d.get("message") or {}
        content = msg.get("content")
        if d.get("type") not in ("user", "assistant") or content is None:
            continue
        blocks = [{"type": "text", "text": content}] if isinstance(content, str) else content
        results = [b for b in blocks if b.get("type") == "tool_result"]
        text = " ".join(b.get("text", "") for b in blocks if b.get("type") == "text")
        head = text[:300]
        auto = AUTO.search(head)
        if d.get("isMeta") and not auto and not results:  # the text of a skill, a note before a local command: ends no wait
            continue
        if d["type"] == "user" and not results and last is not None:
            wait["background" if auto else "question" if ASKED.search(said) else "report"] += max(0.0, t - last)
        first, last = t if first is None else first, t if last is None else max(last, t)
        for b in blocks:
            if d["type"] == "assistant" and b.get("type") == "text":
                said = b.get("text", "").strip()
            if b.get("type") == "tool_use":
                i = b.get("input") or {}
                label = i.get("description") or i.get("skill") or i.get("file_path") or " ".join((i.get("command") or "").split())[:90]
                calls[b["id"]] = (t, b["name"], label, i.get("command") or "")
                if re.search(a.tests, i.get("command") or ""):
                    tests.append(label)
        for b in results:
            if b.get("tool_use_id") not in calls:
                continue
            t0, name, label, _ = calls[b["tool_use_id"]]
            if name == "AskUserQuestion":         # the user is answering: not a tool at work
                wait["question"] += t - t0
                continue
            tools.append((t0, t, name, label))
            c = b.get("content")
            c = c if isinstance(c, str) else " ".join(x.get("text", "") for x in c or [] if isinstance(x, dict))
            if b.get("is_error"):
                errors.append((label or name, next((x for x in c.splitlines() if x.strip()), "")))
        u = msg.get("usage") or {}
        if u:
            out_tokens[msg.get("id")] = u.get("output_tokens") or 0
            cached[msg.get("id")] = u.get("cache_read_input_tokens") or 0
            now = sum(u.get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
            sizes[msg.get("id")] = now
            if now >= BIG and big_at is None:
                big_at = t
    if first is None:
        sys.exit("nothing in that time range")

    total = last - first
    in_tools = union([(x, y) for x, y, _, _ in tools])
    model = max(0.0, total - in_tools - sum(wait.values()))
    stamp = lambda t: D.datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M")
    print("%s  %s to %s" % (os.path.basename(a.path), stamp(first), stamp(last)))
    print("total %s = model %s + tools %s + background %s + user %s   (min:s)"
          % tuple(map(mins, (total, model, in_tools, wait["background"], wait["question"] + wait["report"]))))
    print("user = after a question %s + after a report %s" % (mins(wait["question"]), mins(wait["report"])))

    history = commits(a.git) if a.git else None
    agents = []
    for p in sorted(glob.glob(a.path[:-len(".jsonl")] + "/subagents/**/*.jsonl", recursive=True)):
        try:
            g = agent(p, a.since, a.until, a.tests)
        except (AttributeError, KeyError, TypeError) as e:     # the format may change: one file must not stop the rest
            print("not read: %s (%s)" % (os.path.basename(p), e))
            continue
        if g["spans"] and history and g["spans"][0][0] > history[0]:
            print("not counted, started after the last commit: %s" % (g["name"] or g["id"]))
        elif g["spans"]:
            agents.append(g)
    if agents:
        spans = [x for g in agents for x in g["spans"]]
        spent, wall = sum(y - x for x, y in spans), union(spans)
        print("agents: %d, %s of work in %s of time (%.1f at once)" % (len(agents), mins(spent), mins(wall), spent / wall if wall else 1))
        print("  worked  context      written  paid again        tests")
        for g in sorted(agents, key=lambda g: g["spans"][0][0]):
            print("  %6s  %3dk to %3dk  %6d  %d x = %7d  %5d  %s" % (
                mins(sum(y - x for x, y in g["spans"])), g["sizes"][0] // 1000, max(g["sizes"]) // 1000, g["written"],
                g["again"], g["again_tokens"], g["tests"], g["name"][:50])
                + ("  <- ended last" if g["spans"][-1][1] == max(y for _, y in spans) else ""))
    ordered = sorted(sizes.values()) or [0]
    print("tokens: %d written, context median %d, largest %d, %d compactions"
          % (sum(out_tokens.values()), ordered[len(ordered) // 2], ordered[-1], compactions))
    print("  read from the cache: %.2fM by this conversation, %.2fM by its agents" % (sum(cached.values()) / 1e6, sum(g["cached"] for g in agents) / 1e6))
    if sizes:
        print("  context at the first answer: %d (settings: plugins, connectors, skills); %d of %d answers above %dk"
              % (next(iter(sizes.values())), sum(n >= BIG for n in sizes.values()), len(sizes), BIG // 1000))
    often = [x for x in (history[1] if history else collections.Counter()).most_common(5) if x[1] >= 3]
    if often:
        print("files changed by 3 or more commits: " + ", ".join("%s %dx" % x for x in often))
    if big_at is not None:
        print("context passed %dk after %s" % (BIG // 1000, mins(big_at - first)))
    print("test commands: %d" % len(tests))
    for label, n in collections.Counter(tests).most_common(5):
        if n > 1:
            print("  %dx %s" % (n, label[:90]))
    print("failed calls: %d" % len(errors))
    for label, line in errors:
        print("  %s: %s" % (label[:60], line[:110]))
    print("slowest calls:")
    for x, y, name, label in sorted(tools, key=lambda r: r[0] - r[1])[:6]:
        print("  %6s  %s %s" % (mins(y - x), name, label[:80]))
    read = sum(cached.values()) + sum(g["cached"] for g in agents)
    print("dev-flow-log: wall %s = model %s + tools %s + background %s + user %s; agents %d, paid again %.2fM; cache read %.2fM; "
          "coordinator context median %d%s" % (*map(mins, (total, model, in_tools, wait["background"], wait["question"] + wait["report"])),
                                               len(agents), sum(g["again_tokens"] for g in agents) / 1e6, read / 1e6, ordered[len(ordered) // 2],
                                               "; per task %.2fM cache read" % (read / a.tasks / 1e6) if a.tasks else ""))


if __name__ == "__main__":
    main()
