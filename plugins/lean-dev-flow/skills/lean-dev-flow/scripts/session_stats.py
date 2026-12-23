#!/usr/bin/env python3
"""Where the time of a Claude Code session went, for the row in dev-flow-log.md (SKILL.md section 10).

    session_stats.py [TRANSCRIPT.jsonl] [--since 2026-01-31T14:00] [--until ...]

Times are local. Without a path: the newest transcript of this directory's project, an internal format that may change.
tools: a foreground call ran. background, user: the turn had ended, and a background task or the user came next. model: the rest.
nobody wrote: the time without the user in which neither this conversation nor an agent was writing (from the latest row before
an answer to that answer). Each second goes to the command that ran then, a background one until its notification; to the one
that ended last if there were several. Waiting for an agent is no command.
"""
import argparse, collections, datetime as D, glob, json, os, re, sys

ASKED = re.compile(r"[?？][\s*_）)」]*$")
BIG = 150_000          # tokens; answers with a context above it are counted
AUTO = re.compile(r"<task-notification>|\[SYSTEM NOTIFICATION|Another Claude session sent|<agent-message")
AWAY = 20 * 60         # seconds; no answer takes that long (13 min seen): the computer slept, or the row of the user is missing
GOAL = 0.25            # the part of the time without the user in which nobody writes should not be above it
DONE = re.compile(r"\s*<task-notification>.*?<tool-use-id>([^<]+)", re.S)
NO_COMMAND = {"Agent", "Task", "Workflow", "AskUserQuestion"}      # waiting for a model or the user
# In the label of a command: the folder it starts in, how long it sleeps, the folders of paths.
NOISE = re.compile(r"^((cd|export) \S+?(;| &&) ?)+|(?<=\bsleep) \d+\w*|[^\s'\"=;|]*/(?=\w)")
BG = re.compile(r"""(?:bg\.sh|\$\w+|\$\{\w+\})["']? (run|wait) ([\w.-]+)""")      # bg.sh is often called through a variable
KEYS = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")


def when(s):
    return D.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def note(d, t, calls, jobs):
    """Adds to calls what a row says about a tool call, id: (start, end, tool, label, name for the log). The end is None
    until it is seen. Waiting for a job of bg.sh has the names of the call that started it, kept in jobs."""
    content = (d.get("message") or {}).get("content")
    if d.get("type") == "attachment":             # a notification that came while the model was at work
        content = (d.get("attachment") or {}).get("prompt")
    for b in [{"type": "text", "text": content}] if isinstance(content, str) else content or []:
        if b.get("type") == "tool_use":
            i = b.get("input") or {}
            label = (i.get("description") or i.get("skill") or i.get("file_path")
                     or NOISE.sub("", " ".join((i.get("command") or "")[:500].split())) or b["name"])
            names = [" ".join(str(x).split())[:80] for x in (label, i.get("description") or b["name"])]
            for what, job in BG.findall(i.get("command") or ""):
                names = jobs.get(job, names) if what == "wait" else names
                jobs[job] = names
            calls[b["id"]] = (t, None, b["name"], *names)
        ended = b.get("tool_use_id") or (DONE.match(b.get("text") or "") or ("", ""))[1]
        if ended in calls and calls[ended][1] is None and "backgroundTaskId" not in (d.get("toolUseResult") or ""):
            calls[ended] = (calls[ended][0], t, *calls[ended][2:])


def load(path, since, until, writing, calls, sidechain=True):
    """(time, row) of the rows between since and until. Adds to writing the spans in which the model of this transcript wrote,
    and to calls every tool call of the file: one can start before since or end after until."""
    before, jobs = None, {}          # before: the latest time so far, some rows are noted after a later one
    with open(path, errors="replace") as f:
        for line in f:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if not isinstance(d, dict) or not d.get("timestamp") or d.get("isSidechain") and not sidechain:
                continue
            t = when(d["timestamp"])
            note(d, t, calls, jobs)
            if not since <= t <= until:
                continue
            if d.get("type") == "assistant" and before is not None and t - before <= AWAY:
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


def shares(busy, commands, start, stop):
    """(seconds, label, name for the log) of what ran between start and stop outside the busy spans."""
    gaps, same = [], collections.defaultdict(list)          # same: the seconds and the name of every run of a command
    for a, b in sorted(busy) + [(stop, stop)]:
        if a > start:
            gaps.append((start, min(a, stop)))
        start = max(start, b)
    for a, b, _, label, name in sorted(commands, key=lambda c: -c[1]):
        ran = 0.0
        while gaps and gaps[-1][1] > a:           # the one that ends last takes its part, those before it get what is left
            x, y = gaps.pop()
            ran += max(0.0, min(y, b) - max(x, a))
            if x < a:
                gaps.append((x, a))
        if ran:
            same[label].append((ran, name))
    times = lambda runs: "%dx " % len(runs) if len(runs) > 1 else ""
    return sorted(((sum(s for s, _ in runs), times(runs) + label, times(runs) + runs[0][1]) for label, runs in same.items()))


def mins(s):
    return "%d:%02d" % divmod(int(round(s)), 60)


def agent(path, since, until):
    """One subagent's transcript: the spans it worked in (a hand-back ends one, the next message starts another), those in
    which it wrote, and the tokens paid for again because a wait outlived the prompt cache."""
    spans, start, last, size, again, handed, cached, writing, calls = [], None, None, 0, 0, set(), {}, [], {}
    for t, d in load(path, since, until, writing, calls):
        msg = d.get("message") or {}
        content = msg.get("content")
        if d.get("type") not in ("user", "assistant") or not isinstance(content, (str, list)):
            continue
        if isinstance(content, list) and content and all(b.get("tool_use_id") in handed for b in content):
            continue                              # the answer to its own hand-back: no new work
        start, last = t if start is None else start, t
        u = msg.get("usage") or {}
        if d["type"] == "assistant" and u:
            read, new = u.get("cache_read_input_tokens") or 0, u.get("cache_creation_input_tokens") or 0
            if msg.get("id") not in cached and new >= 20_000 and read < size / 2:
                again += new
            size = sum(u.get(k) or 0 for k in KEYS)
            cached[msg.get("id")] = read
        for b in content if isinstance(content, list) else []:
            if b.get("type") == "tool_use" and b.get("name") == "SubagentHandback":
                handed.add(b.get("id"))
                spans.append((start, t))
                start = None
    if start is not None:
        spans.append((start, last))
    return dict(spans=spans, writing=writing, calls=calls, cached=sum(cached.values()), again=again)


def version():
    """The version of the plugin this script belongs to: an old copy explains rules that the review finds missing."""
    try:
        with open(os.path.abspath(__file__ + "/../../../../.claude-plugin/plugin.json"), encoding="utf-8") as f:
            return json.load(f)["version"]
    except (OSError, ValueError, KeyError, TypeError):
        return "unknown (no plugin.json next to this script)"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("path", nargs="?")
    ap.add_argument("--since", type=lambda s: D.datetime.fromisoformat(s).timestamp(), default=0)
    ap.add_argument("--until", type=lambda s: D.datetime.fromisoformat(s).timestamp(), default=float("inf"))
    a = ap.parse_args()
    print("lean-dev-flow %s (%s)" % (version(), os.path.abspath(__file__)))
    if not a.path:
        here = os.path.expanduser("~/.claude/projects/" + re.sub(r"[^A-Za-z0-9]", "-", os.getcwd()))      # how Claude Code names it
        found = glob.glob(here + "/*.jsonl")
        if not found:
            sys.exit("no transcripts in %s; give the path" % here)
        a.path = max(found, key=os.path.getmtime)

    calls, tools, sizes, cached = {}, [], {}, {}
    wait, user, writing = collections.Counter(), [], []     # user: the spans of the waits for the user
    first = last = None
    said = ""
    side = os.sep + "subagents" + os.sep in os.path.abspath(a.path)     # a subagent's own transcript: every row is a sidechain
    for t, d in load(a.path, a.since, a.until, writing, calls, side):
        msg = d.get("message") or {}
        content = msg.get("content")
        if d.get("type") not in ("user", "assistant") or content is None or d.get("isCompactSummary"):
            continue
        blocks = [{"type": "text", "text": content}] if isinstance(content, str) else content
        results = [b for b in blocks if b.get("type") == "tool_result"]
        text = " ".join(b.get("text", "") for b in blocks if b.get("type") == "text")
        auto = AUTO.search(text[:300])
        if d.get("isMeta") and not auto and not results:  # the text of a skill, a note before a local command: ends no wait
            continue
        away = d["type"] == "assistant" and last is not None and t - last > AWAY
        if away or d["type"] == "user" and not results and last is not None:
            auto = auto and not away
            wait["background" if auto else "question" if ASKED.search(said) else "report"] += max(0.0, t - last)
            user += [] if auto else [(last, t)]
        first, last = t if first is None else first, t if last is None else max(last, t)
        if d["type"] == "assistant" and text:
            said = text
        for b in results:
            t0, _, name, *_ = calls.get(b.get("tool_use_id"), (-1, None, None))
            if t0 >= a.since and name == "AskUserQuestion":         # the user is answering: not a tool at work
                wait["question"] += t - t0
                user.append((t0, t))
            elif t0 >= a.since:
                tools.append((t0, t))
        u = msg.get("usage") or {}
        if u:
            cached[msg.get("id")] = u.get("cache_read_input_tokens") or 0
            sizes[msg.get("id")] = sum(u.get(k) or 0 for k in KEYS)
    if first is None:
        sys.exit("nothing in that time range")

    agents, unread = [], []
    for p in sorted(glob.glob(a.path[:-len(".jsonl")] + "/subagents/**/*.jsonl", recursive=True)):
        try:
            g = agent(p, a.since, a.until)
        except (OSError, AttributeError, KeyError, TypeError) as e:     # the format may change: one file must not stop the rest
            unread.append("not read: %s (%s); what it wrote counts as time in which nobody wrote" % (os.path.basename(p), e))
            continue
        calls = {**g["calls"], **calls}            # also of one without a row in this time: its command may run through all of it
        if g["spans"]:
            agents.append(g)

    total = last - first
    in_tools = union(tools)
    model = max(0.0, total - in_tools - sum(wait.values()))
    stamp = lambda t: D.datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M")
    print("%s  %s to %s" % (os.path.basename(a.path), stamp(first), stamp(last)))
    print("total %s = model %s + tools %s + background %s + user %s   (min:s)"
          % tuple(map(mins, (total, model, in_tools, wait["background"], wait["question"] + wait["report"]))))
    print("user = after a question %s + after a report %s" % (mins(wait["question"]), mins(wait["report"])))
    without_user = total - union(user, first, last)
    commands = [c for c in calls.values() if c[2] not in NO_COMMAND]
    busy = user + writing + [x for g in agents for x in g["writing"]]
    items = shares(busy, [c for c in commands if c[1] is not None], first, last)
    nobody, ran = total - union(busy, first, last), sum(x for x, *_ in items)
    if nobody - ran > 0.001:                      # less is a rounding error
        items.append((nobody - ran, "nothing ran", "nothing ran"))
    items.sort(reverse=True)
    share = "%d%%" % round(100 * nobody / without_user) if without_user >= 1 else "no share"
    print("\n".join(["nobody wrote %s of %s without the user (%s)" % (mins(nobody), mins(without_user), share), *unread]))
    less = (nobody - GOAL * without_user) / (1 - GOAL)       # a command that gets shorter shortens the whole time too
    if less >= 1:
        print("  above %d%%, %s less would reach it: commands ran in %s (make them shorter, or write while they run), nothing in %s"
              % (100 * GOAL, mins(less), mins(ran), mins(nobody - ran)))
    rest = [(sum(x for x, *_ in items[5:]), "%d others" % len(items[5:]), "")] if items[5:] else []
    for x, label, _ in items[:5] + rest:
        print("  %6s  %3d%%  %s" % (mins(x), round(100 * x / max(1, without_user)), label))
    endless = sum(c[1] is None and first <= c[0] < last for c in commands)
    if endless:
        print("  commands without an end in the record, not in this list: %d" % endless)
    if agents:
        spans = [x for g in agents for x in g["spans"]]
        spent, wall = sum(y - x for x, y in spans), union(spans)
        print("agents: %d, %s of work in %s of time (%.1f at once)" % (len(agents), mins(spent), mins(wall), spent / wall if wall else 1))
    read = sum(cached.values()), sum(g["cached"] for g in agents)
    print("read from the cache: %.2fM by this conversation, %.2fM by its agents" % (read[0] / 1e6, read[1] / 1e6))
    if sizes:
        print("context at the first answer: %d (settings: plugins, connectors, skills); %d of %d answers above %dk"
              % (next(iter(sizes.values())), sum(n >= BIG for n in sizes.values()), len(sizes), BIG // 1000))
    print("dev-flow-log: wall %s = model %s + tools %s + background %s + user %s; agents %d, paid again %.2fM; cache read %.2fM; "
          "nobody wrote %s (%s)" % (*map(mins, (total, model, in_tools, wait["background"], wait["question"] + wait["report"])), len(agents), sum(g["again"] for g in agents) / 1e6, sum(read) / 1e6, mins(nobody), share)
          + (", most: %s %s" % (mins(items[0][0]), items[0][2].replace("|", "/")) if items else "")
          + ("; agents not read: %d" % len(unread) if unread else ""))


if __name__ == "__main__":
    main()
