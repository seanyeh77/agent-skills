#!/usr/bin/env python3
"""Where the time of a Claude Code session went, for the row in dev-flow-log.md after a delivery (SKILL.md section 10).

    session_stats.py [TRANSCRIPT.jsonl] [--since 2026-01-31T14:00] [--until ...] [--tests REGEX] [--git BASE] [--tasks N]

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
"""
import argparse, collections, datetime as D, glob, json, os, re, subprocess, sys

# A command that ends in `| tail` succeeds whatever happened before it, so its output is searched as well.
TROUBLE = re.compile(r"(?m)^(.*(Traceback \(most recent|command not found|No such file or directory|Permission denied)"
                     r"|\s*(FAIL|FAILED|fatal:|error:)\b.*|.*\brc=[1-9]).*$")
ASKED = re.compile(r"[?？][\s*_）)」]*$")
BIG = 150_000          # tokens; the first size at which the plugin's hook speaks
AUTO = re.compile(r"<task-notification>|\[SYSTEM NOTIFICATION|Another Claude session sent|<agent-message")
FROM = re.compile(r'<agent-message from="(\w+)"|<task-id>(\w+)</task-id>')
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


def alone(spans):
    """Seconds in which exactly one of the spans is open."""
    total, open_, before = 0.0, 0, None
    for t, step in sorted([(x, 1) for x, _ in spans] + [(y, -1) for _, y in spans]):
        if open_ == 1:
            total += t - before
        open_, before = open_ + step, t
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
    a = ap.parse_args()
    print("lean-dev-flow %s (%s)" % (version(), os.path.abspath(__file__)))
    if not a.path:
        # Claude Code names the project folder after the path, every other character replaced by a dash.
        here = os.path.expanduser("~/.claude/projects/" + re.sub(r"[^A-Za-z0-9]", "-", os.getcwd()))
        found = glob.glob(here + "/*.jsonl")
        if not found:
            sys.exit("no transcripts in %s; give the path" % here)
        a.path = max(found, key=os.path.getmtime)

    calls, tools, errors, trouble, tests = {}, [], [], [], []
    out_tokens, sizes, cached, compactions, reviews = {}, {}, {}, 0, collections.Counter()
    wait = collections.Counter()
    first = last = None
    said, big_at, outputs, waits = "", None, [], []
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
        if d["type"] == "user" and "Commit security review" in text:     # a plugin that reads every commit
            files = re.search(r"(?m)^Affected files: (.+)$", text)
            reviews.update(x.strip() for x in files[1].split(",")) if files else None
        auto = AUTO.search(head)
        if d.get("isMeta") and not auto and not results:  # the text of a skill, a note before a local command: ends no wait
            continue
        if d["type"] == "user" and not results and last is not None:
            wait["background" if auto else "question" if ASKED.search(said) else "report"] += max(0.0, t - last)
            if auto:
                who = FROM.search(head)
                waits.append((t - last, (who[1] or who[2]) if who else ""))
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
            outputs.append((len(c), label or name))
            hit = TROUBLE.search(c) if name == "Bash" and not b.get("is_error") else None
            if hit:
                trouble.append((label, hit[0].strip()))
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
        print("agents: %d, %s of work in %s of time (%.1f at once; alone for %s)"
              % (len(agents), mins(spent), mins(wall), spent / wall if wall else 1, mins(alone(spans))))
        print("  worked  context      written  paid again        tests")
        for g in sorted(agents, key=lambda g: g["spans"][0][0]):
            print("  %6s  %3dk to %3dk  %6d  %d x = %7d  %5d  %s" % (
                mins(sum(y - x for x, y in g["spans"])), g["sizes"][0] // 1000, max(g["sizes"]) // 1000, g["written"],
                g["again"], g["again_tokens"], g["tests"], g["name"][:50])
                + ("  <- ended last" if g["spans"][-1][1] == max(y for _, y in spans) else ""))
        names = {g["id"]: g["name"] for g in agents}
        print("longest waits for something in the background:")
        for n, who in sorted(waits, reverse=True)[:3]:
            print("  %6s  until %s" % (mins(n), (names.get(who) or who or "a notification")[:60]))
    ordered = sorted(sizes.values()) or [0]
    print("tokens: %d written, context median %d, largest %d, %d compactions"
          % (sum(out_tokens.values()), ordered[len(ordered) // 2], ordered[-1], compactions))
    print("  read from the cache: %.2fM by this conversation, %.2fM by its agents" % (sum(cached.values()) / 1e6, sum(g["cached"] for g in agents) / 1e6))
    if sizes:
        print("  context at the first answer: %d (settings: plugins, connectors, skills); %d of %d answers above %dk"
              % (next(iter(sizes.values())), sum(n >= BIG for n in sizes.values()), len(sizes), BIG // 1000))
    for title, counts, least in (("automated security reviews of the same file", reviews, 2), ("files changed by 3 or more commits", history and history[1], 3)):
        often = [x for x in (counts or collections.Counter()).most_common(5) if x[1] >= least]
        if often:
            print("%s: %s" % (title, ", ".join("%s %dx" % x for x in often)))
    if big_at is not None:
        print("context passed %dk after %s; largest outputs read (characters):" % (BIG // 1000, mins(big_at - first)))
        for n, label in sorted(outputs, reverse=True)[:4]:
            print("  %7d  %s" % (n, label[:80]))
    print("test commands: %d" % len(tests))
    for label, n in collections.Counter(tests).most_common(5):
        if n > 1:
            print("  %dx %s" % (n, label[:90]))
    print("failed calls: %d" % len(errors))
    for label, line in errors:
        print("  %s: %s" % (label[:60], line[:110]))
    print("calls that succeeded but print something like a failure: %d (some are harmless)" % len(trouble))
    for label, line in trouble:
        print("  %s: %s" % (label[:60], line[:110]))
    print("slowest calls:")
    for x, y, name, label in sorted(tools, key=lambda r: r[0] - r[1])[:6]:
        print("  %6s  %s %s" % (mins(y - x), name, label[:80]))
    read = sum(cached.values()) + sum(g["cached"] for g in agents)
    print("dev-flow-log: wall %s = model %s + tools %s + background %s + user %s; agents %d; cache read %.2fM; "
          "coordinator context median %d%s" % (*map(mins, (total, model, in_tools, wait["background"], wait["question"] + wait["report"])),
                                               len(agents), read / 1e6, ordered[len(ordered) // 2],
                                               "; per task %.2fM cache read" % (read / a.tasks / 1e6) if a.tasks else ""))


if __name__ == "__main__":
    main()
