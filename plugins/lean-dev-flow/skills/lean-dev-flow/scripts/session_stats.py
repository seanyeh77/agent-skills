#!/usr/bin/env python3
"""Where the time of a Claude Code session went, for the row in dev-flow-log.md after a delivery (SKILL.md section 10).

    session_stats.py [TRANSCRIPT.jsonl] [--since 2026-01-31T14:00] [--until ...]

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
answer, of any kind, to that answer. Each second of it goes to the command that ran then, of this conversation or an agent, a
background one until its notification; to the one that ended last when there were several. Waiting for an agent is no command.
"""
import argparse, collections, datetime as D, glob, heapq, json, os, re, sys

ASKED = re.compile(r"[?？][\s*_）)」]*$")
BIG = 150_000          # tokens; answers with a context above it are counted
AUTO = re.compile(r"<task-notification>|\[SYSTEM NOTIFICATION|Another Claude session sent|<agent-message")
GOAL = 0.25            # the part of the time without the user in which nobody writes should not be above it
DONE = re.compile(r"\s*<task-notification>.*?<tool-use-id>([^<]+)", re.S)
NO_COMMAND = {"Agent", "Task", "Workflow", "AskUserQuestion"}      # waiting for a model or the user
# In the label of a command: the folder it starts in, how long it sleeps, the folders of paths.
NOISE = re.compile(r"^((cd|export) \S+?(;| &&) ?)+|(?<=\bsleep) \d+\w*|[^\s'\"=;|]*/(?=\w)")
# The program a command runs, or the script it gives to python or a shell, after cd, export and KEY=value. It goes into a
# file under version control: what is not understood (quotes, a subshell) gives no match, never a part of the command.
VALUE = r"""(?:"(?:[^"`\\$]|\$(?!\())*"|'[^']*'|[^\s"'`\\();&|<>])"""
PROGRAM = re.compile(r"\s*(?:(?:cd|export)(?:[ \t]+%s+)+[ \t]*(?:;|&&|\n)\s*|\w+=%s*(?:[ \t]*(?:;|&&)|\s)\s*)*"
                     r"(?:(?:python3?|bash|sh|node)[ \t]+(?:-[IuBxe]+[ \t]+)*(?:[\w.~/-]*/)?(?P<script>[\w.-]+\.(?:py|sh|js|mjs|ts))"
                     r"|(?:[\w.~/-]*/)?(?P<program>[\w.-]+))(?=[\s;&|]|$)" % (VALUE, VALUE))
KEYS = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")


def when(s):
    return D.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def note(d, t, calls):
    """Adds to calls what a row says about a tool call, id: (start, end, tool, label, name for the log).
    The end is None until it is seen."""
    content = (d.get("message") or {}).get("content")
    if d.get("type") == "attachment":             # a notification that came while the model was at work
        content = (d.get("attachment") or {}).get("prompt")
    for b in [{"type": "text", "text": content}] if isinstance(content, str) else content or []:
        if b.get("type") == "tool_use":
            i = b.get("input") or {}
            label = (i.get("description") or i.get("skill") or i.get("file_path")
                     or NOISE.sub("", " ".join((i.get("command") or "")[:500].split())) or b["name"])
            program = PROGRAM.match(i.get("command") or "")
            name = i.get("description") or program and (program["script"] or program["program"]) or b["name"]
            calls[b["id"]] = (t, None, b["name"], *(" ".join(str(x).split())[:80] for x in (label, name)))
            continue
        result = d.get("toolUseResult")
        if b.get("type") == "tool_result" and not (isinstance(result, dict) and result.get("backgroundTaskId")):
            ended = b.get("tool_use_id")
        else:
            done = DONE.match(b.get("text") or "")
            ended = done and done[1]
        if ended in calls and calls[ended][1] is None:
            calls[ended] = (calls[ended][0], t, *calls[ended][2:])


def load(path, since, until, writing, calls, sidechain=True):
    """(time, row) of the rows between since and until. Adds to writing the spans in which the model of this transcript wrote,
    and to calls every tool call of the file: one can start before since or end after until."""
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
            note(d, t, calls)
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


def shares(busy, commands, start, stop):
    """(seconds, label, name for the log) of what ran between start and stop outside the busy spans, the largest first."""
    spans = sorted([(a, 0, -b, 0) for a, b in busy] + [(c[0], 1, -c[1], n) for n, c in enumerate(commands)], reverse=True)
    cuts = sorted({start, stop, *(x for a, _, b, _ in spans for x in (a, -b) if start < x < stop)})
    running, got = [], collections.Counter()      # on top of running: a busy span, else the command that ends last
    for a, b in zip(cuts, cuts[1:]):
        while spans and spans[-1][0] <= a:
            heapq.heappush(running, spans.pop()[1:])
        while running and -running[0][1] <= a:
            heapq.heappop(running)
        if not running:
            got[None] += b - a
        elif running[0][0]:
            got[running[0][2]] += b - a
    same = collections.defaultdict(list)          # the seconds and the name of every run of a command
    for n, seconds in got.items():
        label, name = ("nothing ran", "nothing ran") if n is None else commands[n][3:]
        same[label].append((seconds, name))
    times = lambda runs: "%dx " % len(runs) if len(runs) > 1 else ""
    return sorted(((sum(s for s, _ in runs), times(runs) + label, times(runs) + runs[0][1]) for label, runs in same.items()), reverse=True)


def mins(s):
    return "%d:%02d" % divmod(int(round(s)), 60)


def agent(path, since, until):
    """One subagent's transcript: the spans it worked in (a hand-back ends one, the next message starts another), those in
    which it wrote, its context, and how often a wait outlived the prompt cache, so that the whole context was paid for again."""
    spans, start, last, seen, sizes, written, again, again_tokens, handed, cached = [], None, None, set(), [], {}, 0, 0, set(), {}
    writing, calls = [], {}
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
            written[msg.get("id")] = u.get("output_tokens") or 0     # one row per block: the last one has the sum
            cached[msg.get("id")] = u.get("cache_read_input_tokens") or 0
        if d["type"] == "assistant" and u and msg.get("id") not in seen:
            seen.add(msg.get("id"))
            read, new = u.get("cache_read_input_tokens") or 0, u.get("cache_creation_input_tokens") or 0
            if sizes and new >= 20_000 and read < sizes[-1] / 2:
                again, again_tokens = again + 1, again_tokens + new
            sizes.append(sum(u.get(k) or 0 for k in KEYS))
        for b in content if isinstance(content, list) else []:
            if b.get("type") == "tool_use" and b.get("name") == "SubagentHandback":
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
    return dict(name=name, spans=spans, writing=writing, calls=calls, sizes=sizes or [0],
                written=sum(written.values()), cached=sum(cached.values()), again=again, again_tokens=again_tokens)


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
    a = ap.parse_args()
    print("lean-dev-flow %s (%s)" % (version(), os.path.abspath(__file__)))
    if not a.path:
        # Claude Code names the project folder after the path, every other character replaced by a dash.
        here = os.path.expanduser("~/.claude/projects/" + re.sub(r"[^A-Za-z0-9]", "-", os.getcwd()))
        found = glob.glob(here + "/*.jsonl")
        if not found:
            sys.exit("no transcripts in %s; give the path" % here)
        a.path = max(found, key=os.path.getmtime)

    calls, tools = {}, []
    out_tokens, sizes, cached, compactions = {}, {}, {}, 0
    wait, user, writing = collections.Counter(), [], []     # user: the spans of the waits for the user
    first = last = None
    said = ""
    side = os.sep + "subagents" + os.sep in os.path.abspath(a.path)     # a subagent's own transcript: every row is a sidechain
    for t, d in load(a.path, a.since, a.until, writing, calls, side):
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
        for b in results:
            if b.get("tool_use_id") not in calls or calls[b["tool_use_id"]][0] < a.since:
                continue
            t0, _, name, *_ = calls[b["tool_use_id"]]
            if name == "AskUserQuestion":         # the user is answering: not a tool at work
                wait["question"] += t - t0
                user.append((t0, t))
                continue
            tools.append((t0, t))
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
            g = agent(p, a.since, a.until)
        except (AttributeError, KeyError, TypeError) as e:     # the format may change: one file must not stop the rest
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
    nobody = sum(x for x, *_ in items)
    if without_user >= 1:                         # less is a rounding error
        share = "%d%%" % round(100 * nobody / without_user)
        print("nobody wrote %s (%s of the time without the user)" % (mins(nobody), share))
    else:
        share = "no share, no time without the user"
        print("nobody wrote %s (%s)" % (mins(nobody), share))
    for x in unread:
        print(x)
    less = (nobody - GOAL * without_user) / (1 - GOAL)       # a command that gets shorter shortens the whole time too
    if less >= 1:
        print("  above %d%%: commands have to take %s less, or something has to be written while they run" % (100 * GOAL, mins(less)))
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
        print("  worked  context      written  paid again")
        for g in sorted(agents, key=lambda g: g["spans"][0][0]):
            print("  %6s  %3dk to %3dk  %6d  %d x = %7d  %s" % (
                mins(sum(y - x for x, y in g["spans"])), g["sizes"][0] // 1000, max(g["sizes"]) // 1000, g["written"],
                g["again"], g["again_tokens"], g["name"][:50])
                + ("  <- ended last" if g["spans"][-1][1] == max(y for _, y in spans) else ""))
    ordered = sorted(sizes.values()) or [0]
    print("tokens: %d written, context median %d, largest %d, %d compactions"
          % (sum(out_tokens.values()), ordered[len(ordered) // 2], ordered[-1], compactions))
    print("  read from the cache: %.2fM by this conversation, %.2fM by its agents" % (sum(cached.values()) / 1e6, sum(g["cached"] for g in agents) / 1e6))
    if sizes:
        print("  context at the first answer: %d (settings: plugins, connectors, skills); %d of %d answers above %dk"
              % (next(iter(sizes.values())), sum(n >= BIG for n in sizes.values()), len(sizes), BIG // 1000))
    read = sum(cached.values()) + sum(g["cached"] for g in agents)
    print("dev-flow-log: wall %s = model %s + tools %s + background %s + user %s; agents %d, paid again %.2fM; cache read %.2fM; "
          "nobody wrote %s (%s)" % (*map(mins, (total, model, in_tools, wait["background"], wait["question"] + wait["report"])), len(agents), sum(g["again_tokens"] for g in agents) / 1e6, read / 1e6, mins(nobody), share)
          + (", most: %s %s" % (mins(items[0][0]), items[0][2]) if items else "")
          + ("; agents not read: %d" % len(unread) if unread else ""))


if __name__ == "__main__":
    main()
