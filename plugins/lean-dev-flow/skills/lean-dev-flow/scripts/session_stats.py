#!/usr/bin/env python3
"""Where the time of a Claude Code session went, for the review after a feature (see references/maintain.md).

    session_stats.py [TRANSCRIPT.jsonl] [--since 2026-01-31T14:00] [--until ...] [--tests REGEX] [--git BASE]

Without a path: the newest transcript of the current directory's project. Times are local. Read-only, stays on this
machine. The transcript is an internal format that may change: figures that look wrong should be checked by hand.

Every second between the first and the last event belongs to exactly one group:
  tools        a foreground tool call is running
  model        the model is writing or thinking (everything that is left)
  background   the turn has ended and the next thing that happens is a background task or agent reporting back
  user         the turn has ended and the next thing that happens is a message from the user; split by
               whether the last thing said was a question
--git BASE, run inside the repository: files that three or more commits since BASE changed, and agents that started after
the last commit (a review of the work, not a part of it) are left out of the sums.
"""
import argparse, collections, datetime as D, glob, json, os, re, subprocess, sys

# A command that ends in `| tail` succeeds whatever happened before it, so its output is searched as well.
TROUBLE = re.compile(r"(?m)^(.*(Traceback \(most recent|command not found|No such file or directory|Permission denied)"
                     r"|\s*(FAIL|FAILED|fatal:|error:)\b.*|.*\brc=[1-9]).*$")
ASKED = re.compile(r"[?？][\s*_）)」]*$")
BIG = 150_000          # tokens; the first size at which the plugin's hook speaks
AUTO = re.compile(r"<task-notification>|\[SYSTEM NOTIFICATION|Another Claude session sent|<agent-message")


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


def usage(events):
    """{message id: (written, read from the cache, written to the cache, context)}; a message has one row per block."""
    found = {}
    for _, d in events:
        msg = d.get("message") or {}
        u = msg.get("usage")
        if u:
            fresh, read, new = (u.get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
            found[msg.get("id")] = (u.get("output_tokens") or 0, read, new, fresh + read + new)
    return found


def agent(path, since, until):
    events = [(t, d) for t, d in load(path) if since <= t <= until]
    if not events:
        return None
    starts, spans = {}, []
    for t, d in events:
        content = (d.get("message") or {}).get("content")
        for b in content if isinstance(content, list) else []:
            if b.get("type") == "tool_use":
                starts[b["id"]] = t
            elif b.get("type") == "tool_result" and b.get("tool_use_id") in starts:
                spans.append((starts[b["tool_use_id"]], t))
    name = os.path.basename(path)[:-len(".jsonl")]
    try:
        with open(path[:-len(".jsonl")] + ".meta.json") as f:
            name = json.load(f).get("description") or name
    except (OSError, ValueError, AttributeError):
        pass
    return {"name": name, "from": events[0][0], "to": max(t for t, _ in events), "tools": union(spans), "use": usage(events)}


def commits(base):
    """(time of the last commit, {file: commits that changed it}) since BASE, or None."""
    r = subprocess.run(["git", "log", "--no-merges", "--format=%x00%ct", "--name-only", base + "..HEAD"], capture_output=True, text=True)
    if r.returncode or not r.stdout.strip():
        print("--git %s: %s" % (base, r.stderr.strip().split("\n")[0] or "no commits"))
        return None
    parts = [c.split() for c in r.stdout.split("\0") if c.strip()]
    return max(int(p[0]) for p in parts), collections.Counter(f for p in parts for f in set(p[1:]))


def union(spans):
    total, end = 0.0, float("-inf")
    for a, b in sorted(spans):
        total += max(0.0, b - max(a, end))
        end = max(end, b)
    return total


def mins(s):
    return "%d:%02d" % divmod(int(round(s)), 60)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("path", nargs="?")
    ap.add_argument("--since", type=lambda s: D.datetime.fromisoformat(s).timestamp(), default=0)
    ap.add_argument("--until", type=lambda s: D.datetime.fromisoformat(s).timestamp(), default=float("inf"))
    ap.add_argument("--tests", default=r"\b(pytest|vitest|jest|unittest|(pnpm|npm|yarn|go|cargo) (run )?test)\b|tests?/\S*run\S*\.sh")
    ap.add_argument("--git", metavar="BASE")
    a = ap.parse_args()
    if not a.path:
        # Claude Code names the project folder after the path, every other character replaced by a dash.
        here = os.path.expanduser("~/.claude/projects/" + re.sub(r"[^A-Za-z0-9]", "-", os.getcwd()))
        found = glob.glob(here + "/*.jsonl")
        if not found:
            sys.exit("no transcripts in %s; give the path" % here)
        a.path = max(found, key=os.path.getmtime)

    calls, tools, errors, trouble, tests = {}, [], [], [], []
    reviews, seen, compactions = collections.Counter(), [], 0
    wait = collections.Counter()
    first = last = None
    said, big_at, outputs = "", None, []
    for t, d in load(a.path):
        if d.get("isSidechain") or not a.since <= t <= a.until:
            continue
        if d.get("isCompactSummary"):
            compactions += 1
            continue
        msg = d.get("message") or {}
        content = msg.get("content")
        if d.get("type") not in ("user", "assistant") or content is None:
            continue
        seen.append((t, d))
        blocks = [{"type": "text", "text": content}] if isinstance(content, str) else content
        results = [b for b in blocks if b.get("type") == "tool_result"]
        for b in blocks:
            files = re.search(r"(?m)^Affected files: (.+)$", b.get("text", "")) if d["type"] == "user" and "Commit security review" in b.get("text", "") else None
            reviews.update(x.strip() for x in files[1].split(",")) if files else None
        auto = AUTO.search(" ".join(b.get("text", "") for b in blocks if b.get("type") == "text")[:300])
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
            now = sum(u.get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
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
    for p in glob.glob(a.path[:-len(".jsonl")] + "/subagents/**/*.jsonl", recursive=True):
        try:
            agents.append(agent(p, a.since, a.until))
        except (AttributeError, KeyError, TypeError) as e:   # the format may change: one file must not stop the rest
            print("not read: %s (%s)" % (os.path.basename(p), e))
    agents = sorted(filter(None, agents), key=lambda x: x["from"])
    late = [x for x in agents if history and x["from"] > history[0]]
    agents = [x for x in agents if x not in late]
    if agents:
        spans = [(x["from"], x["to"]) for x in agents]
        spent, wall = sum(y - x for x, y in spans), union(spans)
        print("agents: %d, %s of work in %s of time (%.1f at once)" % (len(agents), mins(spent), mins(wall), spent / wall if wall else 1))
        if late:
            print("  not counted, started after the last commit: " + ", ".join(x["name"] for x in late))
        print("  %6s %6s %6s %8s %8s  %s" % ("start", "time", "tools", "written", "context", "(context = largest)"))
        end = max(x["to"] for x in agents)
        for x in agents:
            print("  %6s %6s %6s %8d %8d  %s%s" % (mins(x["from"] - first), mins(x["to"] - x["from"]), mins(x["tools"]), sum(u[0] for u in x["use"].values()),
                  max([u[3] for u in x["use"].values()] or [0]), x["name"], "  <- ended last" if x["to"] == end else ""))
    own = usage(seen)
    sizes = [u[3] for u in own.values()]
    ordered = sorted(sizes) or [0]
    print("tokens: %d written, context median %d, largest %d, %d compactions"
          % (sum(u[0] for u in own.values()), ordered[len(ordered) // 2], ordered[-1], compactions))
    total_of = lambda uses: tuple(sum(u[k] for u in uses) / 1e6 for k in (0, 1, 2))
    print("  this conversation: %.2fM written, %.2fM read from the cache, %.2fM added to it" % total_of(own.values()))
    if agents:
        print("  its agents:        %.2fM written, %.2fM read from the cache, %.2fM added to it" % total_of([u for x in agents for u in x["use"].values()]))
    if sizes:
        print("  context at the first answer: %d (settings: plugins, connectors, skills); %d of %d answers above %dk"
              % (sizes[0], sum(n >= BIG for n in sizes), len(sizes), BIG // 1000))
    for title, counts, least in (("automated security reviews of the same file", reviews, 2), ("files changed by 3 or more commits", history and history[1], 3)):
        often = [(f, n) for f, n in (counts or collections.Counter()).most_common(5) if n >= least]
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


if __name__ == "__main__":
    main()
