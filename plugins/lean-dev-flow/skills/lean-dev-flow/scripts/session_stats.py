#!/usr/bin/env python3
"""Where the time of a Claude Code session went, for the row in dev-flow-log.md after a delivery (SKILL.md section 10).

    session_stats.py [TRANSCRIPT.jsonl] [--since 2026-01-31T14:00] [--until ...] [--tests REGEX]

The first line names the version of the plugin that holds this script. Without a path: the newest transcript of the current directory's project. Times are local. Read-only, stays on this
machine. The transcript is an internal format that may change: figures that look wrong should be checked by hand.

Every second between the first and the last event belongs to exactly one group:
  tools        a foreground tool call is running
  model        the model is writing or thinking (everything that is left)
  background   the turn has ended and the next thing that happens is a background task or agent reporting back
  user         the turn has ended and the next thing that happens is a message from the user; split by
               whether the last thing said was a question
"nobody wrote" is counted on its own: of the time without the user, the part in which no model was writing, neither this
conversation nor one of its agents, so only commands and background jobs ran. A model writes from the latest row before an
answer, of any kind, to that answer.
"""
import argparse, collections, datetime as D, glob, json, os, re, sys

ASKED = re.compile(r"[?？][\s*_）)」]*$")
BIG = 150_000          # tokens; answers with a context above it are counted
AUTO = re.compile(r"<task-notification>|\[SYSTEM NOTIFICATION|Another Claude session sent|<agent-message")
KEYS = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")


def when(s):
    return D.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def load(path, since, until, writing, sidechain=True):
    """(time, row) of the rows between since and until. Adds to writing the spans in which the model of this transcript wrote."""
    before = None          # the latest time so far: some rows are noted after a later one
    with open(path, errors="replace") as f:
        for line in f:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if not isinstance(d, dict) or not d.get("timestamp") or d.get("isSidechain") and not sidechain:
                continue
            t = when(d["timestamp"])
            if not since <= t <= until:
                continue
            if d.get("type") == "assistant" and before is not None:
                writing.append((before, t))
            before = t if before is None else max(before, t)
            yield t, d


def union(spans, start=float("-inf"), stop=float("inf")):
    """The seconds between start and stop that the spans cover, those that overlap once."""
    total, end = 0.0, start
    for a, b in sorted(spans):
        total += max(0.0, min(b, stop) - max(a, end))
        end = max(end, b)
    return total


def mins(s):
    return "%d:%02d" % divmod(int(round(s)), 60)


def agent(path, since, until, tests):
    """One subagent's transcript: the spans it worked in (a hand-back ends one, the next message starts another), those in
    which it wrote, its context, and how often a wait outlived the prompt cache, so that the whole context was paid for again."""
    spans, start, last, seen, sizes, written, again, again_tokens, ran, handed, cached = [], None, None, set(), [], {}, 0, 0, 0, set(), {}
    writing = []
    for t, d in load(path, since, until, writing):
        msg = d.get("message") or {}
        content = msg.get("content")
        if d.get("type") not in ("user", "assistant") or not isinstance(content, (str, list)):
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
    return dict(id=os.path.basename(path)[len("agent-"):-len(".jsonl")], name=name, spans=spans, writing=writing, sizes=sizes or [0],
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
    a = ap.parse_args()
    print("lean-dev-flow %s (%s)" % (version(), os.path.abspath(__file__)))
    if not a.path:
        # Claude Code names the project folder after the path, every other character replaced by a dash.
        here = os.path.expanduser("~/.claude/projects/" + re.sub(r"[^A-Za-z0-9]", "-", os.getcwd()))
        found = glob.glob(here + "/*.jsonl")
        if not found:
            sys.exit("no transcripts in %s; give the path" % here)
        a.path = max(found, key=os.path.getmtime)

    calls, tools, errors, tests = {}, [], [], []
    out_tokens, sizes, cached, compactions = {}, {}, {}, 0
    wait, user, writing = collections.Counter(), [], []     # user: the spans of the waits for the user
    first = last = None
    said = ""
    side = os.sep + "subagents" + os.sep in os.path.abspath(a.path)     # a subagent's own transcript: every row is a sidechain
    for t, d in load(a.path, a.since, a.until, writing, side):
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
            user += [] if auto else [(last, t)]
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
                user.append((t0, t))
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
            sizes[msg.get("id")] = sum(u.get(k) or 0 for k in KEYS)
    if first is None:
        sys.exit("nothing in that time range")

    agents, unread = [], []
    for p in sorted(glob.glob(a.path[:-len(".jsonl")] + "/subagents/**/*.jsonl", recursive=True)):
        try:
            g = agent(p, a.since, a.until, a.tests)
        except (AttributeError, KeyError, TypeError) as e:     # the format may change: one file must not stop the rest
            unread.append("not read: %s (%s); what it wrote counts as time in which nobody wrote" % (os.path.basename(p), e))
            continue
        if g["spans"]:
            agents.append(g)

    total = last - first
    in_tools = union([(x, y) for x, y, _, _ in tools])
    model = max(0.0, total - in_tools - sum(wait.values()))
    stamp = lambda t: D.datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M")
    print("%s  %s to %s" % (os.path.basename(a.path), stamp(first), stamp(last)))
    print("total %s = model %s + tools %s + background %s + user %s   (min:s)"
          % tuple(map(mins, (total, model, in_tools, wait["background"], wait["question"] + wait["report"]))))
    print("user = after a question %s + after a report %s" % (mins(wait["question"]), mins(wait["report"])))
    without_user = total - union(user, first, last)
    nobody = total - union(user + writing + [x for g in agents for x in g["writing"]], first, last)
    share = round(100 * nobody / without_user) if without_user else 0
    print("\n".join(["nobody wrote %s (%d%% of the time without the user)" % (mins(nobody), share), *unread]))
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
          "nobody wrote %s (%d%%)" % (*map(mins, (total, model, in_tools, wait["background"], wait["question"] + wait["report"])), len(agents), sum(g["again_tokens"] for g in agents) / 1e6, read / 1e6, mins(nobody), share)
          + ("; agents not read: %d" % len(unread) if unread else ""))


if __name__ == "__main__":
    main()
