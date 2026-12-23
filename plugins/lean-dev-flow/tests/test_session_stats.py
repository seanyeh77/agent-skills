#!/usr/bin/env python3
"""python3 test_session_stats.py: where the time goes, on a made-up transcript."""
import json, os, re, subprocess, sys, tempfile, unittest
os.environ["LEAN_DEV_FLOW_LOG"] = "off"   # the hooks run by these tests do not count as real use

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills", "lean-dev-flow", "scripts", "session_stats.py")


def ev(minute, kind, content, **more):
    return dict({"timestamp": "2026-01-02T00:%02d:00Z" % minute, "type": kind, "message": {"id": str(minute), "content": content}}, **more)


def text(said):
    return [{"type": "text", "text": said}]


def call(minute, id, name="Bash", **input):
    return ev(minute, "assistant", [{"type": "tool_use", "id": id, "name": name, "input": input}])


def result(minute, id, content="", **more):
    return ev(minute, "user", [{"type": "tool_result", "tool_use_id": id, "content": content}], **more)


def moved(minute, id):
    """The result of a command that goes on in the background."""
    return result(minute, id, "Command running in background", toolUseResult={"backgroundTaskId": "t" + id})


def notice(id):
    return "<task-notification>\n<task-id>t%s</task-id>\n<tool-use-id>%s</tool-use-id>\n<status>completed</status>" % (id, id)


def run(main, *agents, args=()):
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(d + "/t/subagents")
        for name, events in [("t.jsonl", main)] + [("t/subagents/agent-%d.jsonl" % n, e) for n, e in enumerate(agents)]:
            with open(d + "/" + name, "w") as f:
                f.write("".join(json.dumps(e) + "\n" for e in events))
        return subprocess.run([sys.executable, SCRIPT, d + "/t.jsonl", *args], capture_output=True, text=True, check=True).stdout


class Split(unittest.TestCase):
    def total(self, *events):
        with tempfile.TemporaryDirectory() as d:
            with open(d + "/t.jsonl", "w") as f:
                f.write("".join(json.dumps(e) + "\n" for e in events))
            out = subprocess.run([sys.executable, SCRIPT, d + "/t.jsonl"], capture_output=True, text=True, check=True).stdout
        return next(x for x in out.splitlines() if x.startswith("total"))

    def test_waiting_for_an_agent_is_not_model_time(self):
        hand_back = 'Another Claude session sent a message:\n<agent-message from="a1">\n[Subagent hand-back] done'
        for text, more in ((hand_back, {"isMeta": True}), ("<task-notification>\n<task-id>b1", {})):
            self.assertIn("total 33:00 = model 3:00 + tools 0:00 + background 30:00 + user 0:00", self.total(
                ev(0, "user", "go"), ev(2, "assistant", [{"type": "text", "text": "An agent is on it."}]),
                ev(32, "user", text, **more), ev(33, "assistant", [{"type": "text", "text": "Done."}])), text)

    def test_other_rows_of_the_harness(self):
        # The text of a skill arrives while the model works; the note before a local command ends a wait for the user.
        self.assertIn("total 14:00 = model 4:00 + tools 0:00 + background 0:00 + user 10:00", self.total(
            ev(0, "user", "go"), ev(2, "user", [{"type": "text", "text": "Base directory for this skill: /x"}], isMeta=True),
            ev(3, "assistant", [{"type": "text", "text": "Done."}]),
            ev(13, "user", "<local-command-caveat>The command below", isMeta=True), ev(13, "user", "<command-name>/model</command-name>"),
            ev(14, "assistant", [{"type": "text", "text": "ok"}])))


class Version(unittest.TestCase):
    def test_first_line_names_the_plugin_version(self):
        root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
        with open(os.path.join(root, ".claude-plugin", "plugin.json")) as f:
            want = json.load(f)["version"]
        with tempfile.TemporaryDirectory() as d:
            with open(d + "/t.jsonl", "w") as f:
                f.write(json.dumps(ev(0, "user", "go")) + "\n" + json.dumps(ev(1, "assistant", [{"type": "text", "text": "ok"}])) + "\n")
            out = subprocess.run([sys.executable, SCRIPT, d + "/t.jsonl"], capture_output=True, text=True, check=True).stdout
        self.assertTrue(out.splitlines()[0].startswith("lean-dev-flow %s (" % want), out.splitlines()[0])

    def test_a_copy_without_plugin_json_says_unknown(self):
        with tempfile.TemporaryDirectory() as d:
            copy = os.path.join(d, "session_stats.py")
            with open(SCRIPT) as src, open(copy, "w") as dst:
                dst.write(src.read())
            with open(d + "/t.jsonl", "w") as f:
                f.write(json.dumps(ev(0, "user", "go")) + "\n")
            out = subprocess.run([sys.executable, copy, d + "/t.jsonl"], capture_output=True, text=True).stdout
        self.assertTrue(out.startswith("lean-dev-flow unknown"), out[:200])


class Agents(unittest.TestCase):
    def test_agents_tokens_reviews_and_rework(self):
        def said(minute, id, written, read, text="x"):
            use = {"output_tokens": written, "input_tokens": 1, "cache_read_input_tokens": read, "cache_creation_input_tokens": 10}
            return {"timestamp": "2026-01-02T00:%02d:00Z" % minute, "type": "assistant",
                    "message": {"id": id, "usage": use, "content": [{"type": "text", "text": text}]}}
        review = "[SYSTEM NOTIFICATION]\nCommit security review found 1 issue\n\nAffected files: a.py, b.py\n"
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(d + "/t/subagents")
            rows = {"t.jsonl": [ev(0, "user", "go"), said(1, "m1", 5, 1000), said(1, "m1", 9, 1000), ev(2, "user", review),
                                ev(3, "user", review.replace(", b.py", "")), said(30, "m2", 1, 200000)],
                    "t/subagents/agent-1.jsonl": [said(4, "a", 100, 50), said(14, "b", 200, 70)],
                    "t/subagents/agent-2.jsonl": [said(5, "a", 7, 50), said(6, "b", 7, 70)],
                    "t/subagents/agent-3.jsonl": [said(25, "a", 7, 50)]}
            for name, events in rows.items():
                with open(d + "/" + name, "w") as f:
                    f.write("".join(json.dumps(e) + "\n" for e in events))
            with open(d + "/t/subagents/agent-1.meta.json", "w") as f:
                json.dump({"description": "the long one"}, f)
            with open(d + "/t/subagents/agent-4.jsonl", "w") as f:       # what it wrote before the row that cannot be read is left out too
                for row in (ev(1, "user", "x"), said(3, "a", 9, 9), {"timestamp": "2026-01-02T00:05:00Z", "message": "another format"}):
                    f.write(json.dumps(row) + "\n")
            def stats(*args):
                return subprocess.run([sys.executable, SCRIPT, d + "/t.jsonl", *args], cwd=d, capture_output=True, text=True, check=True).stdout
            out = stats()
            self.assertIn("agents: 3, 11:00 of work", out)
            self.assertRegex(out, r"10:00 +0k to +0k +300 +0 x = +0  the long one")
            self.assertIn("tokens: 10 written, context median 200011", out)     # the last row of a message counts, not the sum of its rows
            self.assertIn("context at the first answer: 1011", out)
            self.assertIn("1 of 2 answers above 150k", out)
            self.assertRegex(out, r"(?m)^nobody wrote 2:00 .*\nnot read: agent-4.jsonl .*; what it wrote counts as time in which nobody wrote$")
            last = out.splitlines()[-1]
            self.assertTrue(last.startswith("dev-flow-log: wall 30:00 = model "), last)
            for part in ("agents 3", "cache read 0.20M", "nobody wrote 2:00 (7%), most: 2:00 nothing ran; agents not read: 1"):
                self.assertIn(part, last)
            self.assertNotIn("per task", last)


class NobodyWrote(unittest.TestCase):
    """The time without the user in which no model was writing: not this conversation, not an agent."""
    MAIN = [ev(0, "user", "go"), ev(2, "assistant", [{"type": "tool_use", "id": "b", "name": "Bash", "input": {}}]),
            ev(12, "user", [{"type": "tool_result", "tool_use_id": "b", "content": ""}]), ev(13, "assistant", text("An agent is on it.")),
            ev(33, "user", "<task-notification>"), ev(34, "assistant", text("Done.")),
            ev(44, "user", "thanks"), ev(45, "assistant", text("ok"))]     # 45 minutes, 10 of them the user's, 5 of writing

    def wrote(self, want, main, *agents, args=()):
        out = run(main, *agents, args=args)
        lines = out.splitlines()
        minutes, share = want.split()
        self.assertEqual(lines[next(i for i, x in enumerate(lines) if x.startswith("user = ")) + 1],
                         "nobody wrote %s (%s of the time without the user)" % (minutes, share), out)
        self.assertTrue(lines[-1].startswith("dev-flow-log: ") and "; nobody wrote %s (%s)" % (minutes, share) in lines[-1], lines[-1])
        return out

    def test_commands_and_background_jobs_alone(self):
        out = self.wrote("30:00 86%", self.MAIN)                                   # 2-12 and 13-33
        self.assertIn("total 45:00 = model 5:00 + tools 10:00 + background 20:00 + user 10:00", out)

    def test_agents_that_write_at_the_same_time_count_once(self):
        first = [ev(13, "user", "do it"), ev(18, "assistant", text("a")), ev(28, "user", "more"), ev(30, "assistant", text("b"))]
        second = [ev(15, "user", "do it"), ev(20, "assistant", text("c"))]
        self.wrote("21:00 60%", self.MAIN, first, second)                          # without 13-20 and 28-30

    def test_an_agent_that_writes_while_the_user_is_away(self):
        self.wrote("30:00 86%", self.MAIN, [ev(33, "user", "do it"), ev(43, "assistant", text("a"))])

    def test_an_agent_that_waits_for_the_next_message_does_not_write(self):
        out = self.wrote("27:00 77%", self.MAIN, [
            ev(13, "user", "do it"), ev(15, "assistant", [{"type": "tool_use", "id": "h", "name": "SubagentHandback", "input": {}}]),
            ev(15, "user", [{"type": "tool_result", "tool_use_id": "h", "content": ""}]), ev(28, "user", "fix this"), ev(29, "assistant", text("a"))])
        self.assertIn("\nagents: 1, 3:00 of work in 3:00 of time", out)

    def test_only_between_the_first_and_the_last_event_of_the_conversation(self):
        late = [dict(e, timestamp=e["timestamp"].replace("T00", "T01")) for e in self.MAIN]
        early = [ev(50, "user", "do it"), dict(ev(5, "assistant", text("a")), timestamp="2026-01-02T01:05:00Z")]      # 5 of its 15 minutes count, 2 of them the conversation wrote too
        after = [dict(ev(m, k, c), timestamp="2026-01-02T01:%02d:00Z" % m) for m, k, c in ((45, "user", "do it"), (59, "assistant", text("a")))]
        self.wrote("27:00 77%", late, early, after)
        asked = [ev(1, "assistant", [{"type": "tool_use", "id": "q", "name": "AskUserQuestion", "input": {}}]),   # noted after a later row
                 ev(11, "user", [{"type": "tool_result", "tool_use_id": "q", "content": ""}])]
        command = [dict(e, timestamp="2026-01-02T00:%02d:00Z" % m) for e, m in zip(self.MAIN[1:4], (12, 17, 18))]
        self.wrote("5:00 71%", [ev(3, "user", "go"), *asked, *command])            # 15 minutes, 8 of them the user's

    def test_rows_outside_since_and_until_do_not_count(self):
        at = lambda m: "2026-01-02T00:%02d:00+00:00" % m
        agent = [ev(12, "user", "do it"), ev(17, "assistant", text("a")), ev(31, "user", "more"), ev(35, "assistant", text("b"))]
        self.wrote("24:00 69%", self.MAIN, agent)                                  # all of it: without 13-17 and 31-33
        self.wrote("20:00 95%", self.MAIN, agent, args=("--since", at(13), "--until", at(34)))

    def test_the_user_answering_a_question_of_the_tool(self):
        asked = [ev(0, "user", "go"), ev(1, "assistant", [{"type": "tool_use", "id": "q", "name": "AskUserQuestion", "input": {}}]),
                 ev(11, "user", [{"type": "tool_result", "tool_use_id": "q", "content": ""}]), ev(12, "assistant", text("ok"))]
        self.wrote("0:00 0%", asked)

    def test_the_row_before_is_the_latest_one_of_any_kind(self):
        hook = {"timestamp": "2026-01-02T00:05:00Z", "type": "attachment", "attachment": {}}      # a hook ran 5 minutes
        self.wrote("5:00 83%", [ev(0, "user", "go"), hook, ev(6, "assistant", text("ok"))])
        queued = dict(hook, timestamp="2026-01-02T00:03:00Z")                      # came during the command, noted after its result
        self.wrote("10:00 83%", [*self.MAIN[:3], queued, ev(12, "assistant", text("ok"))])

    def test_no_time_without_the_user(self):
        for events in ([ev(0, "user", "go")], [ev(0, "assistant", text("Which one?")), ev(10, "user", "the first")]):
            out = run(events)
            self.assertIn("\nnobody wrote 0:00 (no share, no time without the user)\n", out)      # 0% would look like a good figure
            self.assertTrue(out.endswith("; nobody wrote 0:00 (no share, no time without the user)\n"), out)
            self.assertNotIn("%", out)

    def test_rows_of_an_agent_in_the_conversation_and_an_agents_own_transcript(self):
        side = [dict(e, isSidechain=True) for e in (ev(20, "user", "x"), ev(25, "assistant", text("y")))]
        self.wrote("30:00 86%", self.MAIN[:4] + side + self.MAIN[4:])
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(d + "/subagents")
            with open(d + "/subagents/agent-1.jsonl", "w") as f:
                f.write("".join(json.dumps(dict(e, isSidechain=True)) + "\n" for e in self.MAIN))
            out = subprocess.run([sys.executable, SCRIPT, d + "/subagents/agent-1.jsonl"], capture_output=True, text=True, check=True).stdout
        self.assertIn("nobody wrote 30:00 (86% of the time without the user)", out)


class WhatRan(unittest.TestCase):
    """Which command ran while nobody wrote."""

    def items(self, want, *transcripts, args=(), log=None):
        """The lines under "nobody wrote" are those in want, and their times add up to it. The last line names the first, or log."""
        out = run(*transcripts, args=args)
        rows = [x.split(None, 2) for x in out.splitlines() if re.match(r" +\d+:\d\d +\d+%  ", x)]
        self.assertEqual([(a, c) for a, _, c in rows], want, out)
        seconds = lambda s: int(s.split(":")[0]) * 60 + int(s.split(":")[1])
        nobody = re.search(r"(?m)^nobody wrote (\S+) ", out)[1]
        self.assertEqual(sum(seconds(a) for a, _, _ in rows), seconds(nobody), out)
        if want:
            self.assertTrue(out.splitlines()[-1].endswith(", most: %s %s" % (want[0][0], log or want[0][1])) or "not read" in out, out)
        return out

    def test_the_one_that_ended_last_gets_the_time_of_both(self):
        main = [ev(0, "user", "go"), call(1, "a", description="short"), result(11, "a"), ev(12, "assistant", text("Waiting.")),
                ev(40, "user", "<task-notification>")]
        agent = [ev(4, "user", "do it"), call(5, "b", description="long"), result(20, "b"), ev(21, "assistant", text("ok"))]
        out = self.items([("19:00", "nothing ran"), ("14:00", "long"), ("3:00", "short")], main, agent)     # 1-4; 5-11, 12-20; 21-40
        self.assertRegex(out, r"(?m)^ +14:00 +35%  long$")

    def test_one_that_starts_and_ends_inside_another(self):
        main = [ev(0, "user", "go"), call(1, "a", description="outer"), result(31, "a")]
        agent = [ev(4, "user", "do it"), call(5, "b", description="inner"), result(20, "b")]
        self.items([("29:00", "outer")], main, agent)

    def test_the_same_command_several_times(self):
        self.items([("5:00", "2x check"), ("3:00", "other")], [
            ev(0, "user", "go"), call(1, "a", description="check"), result(3, "a"), call(4, "b", description="other"), result(7, "b"),
            call(8, "c", description="check"), result(11, "c"), ev(12, "assistant", text("ok"))])

    def test_a_background_command_runs_until_its_notification(self):
        start = [ev(0, "user", "go"), call(1, "a", description="check", run_in_background=True), moved(1, "a"), ev(2, "assistant", text("It runs."))]
        self.items([("18:00", "check")], [*start, ev(20, "user", notice("a")), ev(21, "assistant", text("ok"))])
        queued = ev(12, "attachment", "", attachment={"type": "queued_command", "prompt": notice("a")})      # while another command ran
        self.items([("7:00", "other"), ("4:00", "nothing ran"), ("4:00", "check")], [
            *start, ev(6, "user", "<task-notification>"), call(8, "b", description="other"), queued, result(15, "b"),
            ev(16, "assistant", text("ok")), ev(20, "user", "<task-notification>")])

    def test_a_notification_counts_once_and_not_when_it_is_quoted(self):
        main = [ev(0, "user", "go"), call(1, "a", description="check"), moved(3, "a"), call(4, "b", description="read"), result(6, "b", text(notice("a"))),
                ev(7, "assistant", text("It runs.")), ev(8, "user", "Is it this one? " + notice("a")), ev(20, "user", notice("a")), ev(21, "assistant", text("ok")), ev(30, "user", notice("a"))]
        self.items([("17:00", "check"), ("9:00", "nothing ran")], main)

    def test_a_command_goes_on_while_the_user_is_away(self):
        self.items([("12:00", "check")], [
            ev(0, "user", "go"), call(1, "a", description="check", run_in_background=True), moved(1, "a"), ev(2, "assistant", text("Which one?")),
            ev(12, "user", "the first"), ev(13, "assistant", text("ok")), ev(25, "user", notice("a"))])

    def test_no_command_at_all(self):
        self.items([("20:00", "nothing ran")], [ev(0, "user", "go"), ev(1, "assistant", text("An agent is on it.")), ev(21, "user", "<task-notification>")])

    def test_waiting_for_an_agent_is_no_command(self):
        for name in ("Agent", "Task", "Workflow"):
            self.items([("17:00", "nothing ran"), ("12:00", "check")], [
                ev(0, "user", "go"), call(1, "a", name, description="review it"), result(31, "a"), ev(32, "assistant", text("ok"))],
                [ev(1, "user", "review it"), call(2, "b", description="check"), result(14, "b")])

    def test_an_agent_that_cannot_be_read(self):
        out = self.items([("20:00", "nothing ran")], [ev(0, "user", "go"), ev(1, "assistant", text("An agent is on it.")), ev(21, "user", "<task-notification>")],
                         [call(2, "b", description="check"), {"timestamp": "2026-01-02T00:05:00Z", "message": "another format"}])
        self.assertRegex(out, r"(?m)^not read: agent-0.jsonl ")

    def test_a_command_longer_than_the_time_asked_for(self):
        at = lambda m: "2026-01-02T00:%02d:00+00:00" % m
        main = [ev(0, "user", "go"), ev(1, "assistant", text("An agent is on it.")), ev(11, "user", "<task-notification>"), ev(12, "assistant", text("ok")),
                ev(30, "user", "<task-notification>"), ev(50, "assistant", text("ok"))]
        agent = [ev(1, "user", "do it"), call(2, "b", description="check"), result(40, "b")]
        self.items([("18:00", "check")], main, agent, args=("--since", at(11), "--until", at(31)))
        own = [ev(0, "user", "go"), call(1, "a", description="check", run_in_background=True), moved(1, "a"), ev(5, "assistant", text("It runs.")),
               ev(9, "user", "<task-notification>"), ev(10, "assistant", text("ok")), ev(20, "user", "<task-notification>"), ev(40, "user", notice("a"))]
        self.items([("10:00", "check")], own, args=("--since", at(9), "--until", at(21)))

    def test_a_copy_of_the_conversation_in_an_agent(self):
        start = [ev(0, "user", "go"), call(1, "a", description="check", run_in_background=True), moved(1, "a")]
        self.items([("19:00", "check")], [*start, ev(20, "user", notice("a"))], start)

    def test_a_command_without_an_end(self):
        out = self.items([("19:00", "nothing ran")], [ev(0, "user", "go"), call(1, "a", description="check"), moved(1, "a"), ev(20, "user", "<task-notification>")])
        self.assertIn("\n  commands without an end in the record, not in this list: 1\n", out)
        self.assertNotIn("without an end", run([ev(0, "user", "go"), call(1, "a"), result(2, "a"), call(3, "b")]))     # the last one just started

        unanswered = [ev(0, "user", "go"), call(1, "q", "AskUserQuestion"), ev(5, "user", "never mind"), ev(6, "assistant", text("ok"))]
        self.assertNotIn("without an end", run(unanswered))
        at = "2026-01-02T00:03:00+00:00"
        before = [ev(0, "user", "go"), call(1, "a", description="check"), moved(1, "a"), ev(5, "user", "<task-notification>"), ev(6, "assistant", text("ok"))]
        self.assertNotIn("without an end", run(before, args=("--since", at)))

    def test_a_result_whose_call_is_not_in_the_time_asked_for(self):
        main = [result(0, "x"), call(1, "a"), result(11, "a"), ev(12, "assistant", text("ok"))]
        self.assertIn("\ntotal 12:00 = model 2:00 + tools 10:00 ", run(main))
        self.assertIn("\ntotal 1:00 = model 1:00 + tools 0:00 ", run(main, args=("--since", "2026-01-02T00:05:00+00:00")))

    def test_five_and_the_rest(self):
        def main(n):
            calls = [(call(m, str(m), description="c%d" % m), result(m + 1 + m // 7, str(m))) for m in range(0, 7 * n, 7)]
            return [ev(0, "user", "go"), *(e for pair in calls for e in pair)]
        top = [("7:00", "c42"), ("6:00", "c35"), ("5:00", "c28"), ("4:00", "c21"), ("3:00", "c14")]
        self.items([*top, ("3:00", "2 others")], main(7))
        self.items([*top[2:], ("2:00", "c7"), ("1:00", "c0")], main(5))

    def test_the_goal_of_a_quarter(self):
        def main(minutes):      # of 40 minutes without the user
            return [ev(0, "user", "go"), call(1, "a", description="check"), result(1 + minutes, "a"), ev(40, "assistant", text("ok"))]
        self.assertIn("\n  above 25%: commands have to take 13:20 less,", run(main(20)))      # then 6:40 of 26:40
        self.assertIn("\n  above 25%: commands have to take 1:20 less,", run(main(11)))
        self.assertNotIn("above", run(main(10)))

    def test_the_name_of_a_command_without_a_description(self):
        for command, want in (("cd /a/b c.txt", "cd b c.txt"), ("cd /a/b && export X=/c/d; python3 /e/f/check.py\n  --all 'x/y z'", "python3 check.py --all 'y z'"),
                              ("python3 -c 1 / 2", "python3 -c 1 / 2"), ("x" * 90, "x" * 80), ("", "Bash"),
                              ("cd /a/b &&\n  export X=1; go", "go"), ("sleep 570; cat /a/b/log", "sleep; cat log")):
            self.items([("9:00", want)], [ev(0, "user", "go"), call(1, "a", command=command), result(10, "a")], log=self.log_name(command))
        self.items([("9:00", "two lines")], [ev(0, "user", "go"), call(1, "a", command="x", description="two\nlines"), result(10, "a")])

    def log_name(self, command):
        """What the line for the log says about a command without a description."""
        out = run([ev(0, "user", "go"), call(1, "a", command=command), result(10, "a")])
        return re.search(r", most: 9:00 (.*)$", out.splitlines()[-1])[1]

    def test_the_line_for_the_log_names_only_the_program(self):
        for command, want in (
                ("sleep 570; cat /a/secret", "sleep"), ("/a/secret/bin/tool --key secret", "tool"), ("~/secret/x.sh secret", "x.sh"),
                ("python3 -I /a/secret/mutate.py secret.json", "mutate.py"), ("bash secret/run.sh 2>&1 | tail", "run.sh"),
                ("python3 -c 'secret'", "python3"), ("python3 -c secret.py", "python3"), ("python3 -m secret", "python3"), ("python3 secret", "python3"),
                ("KEY=secret OTHER='secret secret secret' tool secret", "tool"), ("KEY=secret; tool", "tool"), ("KEY= tool", "tool"),
                ('KEY="secret; secret secret" && tool', "tool"), ('KEY="$HOME/secret" tool', "tool"),
                ("cd /a/secret && python3 check.py", "check.py"), ("cd '/a secret/b secret'; tool", "tool"), ("cd /a/secret\ntool", "tool"),
                ("export KEY=secret B=secret; cd $X/secret && KEY=secret tool", "tool"), ("grep secret /a/secret | sort", "grep"),
                # not understood: the name of the tool
                ('KEY=$(cat secret secret secret) tool', "Bash"), ('KEY="$(cat "a secret secret")" tool', "Bash"), ("KEY=`cat secret secret` tool", "Bash"), ('KEY="`cat "a secret secret"`" tool', "Bash"),
                ('KEY="a\\"b secret secret" tool', "Bash"), ("KEY=a\\ secret tool", "Bash"), ("KEY='secret secret", "Bash"), ("KEY=secret", "Bash"),
                ("'/a secret/tool' x", "Bash"), ("/a\\ secret/tool x", "Bash"), ("# secret secret\ntool", "Bash"), ("(secret)", "Bash"), ("", "Bash")):
            with self.subTest(command):
                self.assertEqual(self.log_name(command), want)
        twice = [ev(0, "user", "go"), *(e for m in (1, 4) for e in (call(m, str(m), command="sleep %d; cat /a/secret" % m), result(m + 2, str(m))))]
        self.items([("4:00", "2x sleep; cat secret")], twice, log="2x sleep")
        self.items([("9:00", "/a/secret.md")], [ev(0, "user", "go"), call(1, "a", "Read", file_path="/a/secret.md"), result(10, "a")], log="Read")
        self.items([("9:00", "run the check")], [ev(0, "user", "go"), call(1, "a", command="x /a/secret", description="run the check"), result(10, "a")])


if __name__ == "__main__":
    unittest.main()
