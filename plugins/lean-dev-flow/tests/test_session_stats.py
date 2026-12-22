#!/usr/bin/env python3
"""python3 test_session_stats.py: where the time goes, on a made-up transcript."""
import datetime, json, os, subprocess, sys, tempfile, unittest
os.environ["LEAN_DEV_FLOW_LOG"] = "off"   # the hooks run by these tests do not count as real use

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills", "lean-dev-flow", "scripts", "session_stats.py")


def ev(minute, kind, content, **more):
    return dict({"timestamp": "2026-01-02T00:%02d:00Z" % minute, "type": kind, "message": {"id": str(minute), "content": content}}, **more)


def text(said):
    return [{"type": "text", "text": said}]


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
            self.assertRegex(out, r"10:00 +0k to +0k +300 +0 x = +0 +0  the long one")
            self.assertIn("tokens: 10 written, context median 200011", out)     # the last row of a message counts, not the sum of its rows
            self.assertIn("context at the first answer: 1011", out)
            self.assertIn("1 of 2 answers above 150k", out)
            self.assertRegex(out, r"(?m)^nobody wrote 2:00 .*\nnot read: agent-4.jsonl .*; what it wrote counts as time in which nobody wrote$")
            last = out.splitlines()[-1]
            self.assertTrue(last.startswith("dev-flow-log: wall 30:00 = model "), last)
            for part in ("agents 3", "cache read 0.20M", "nobody wrote 2:00 (7%); agents not read: 1"):
                self.assertIn(part, last)
            self.assertNotIn("per task", last)


class NobodyWrote(unittest.TestCase):
    """The time without the user in which no model was writing: not this conversation, not an agent."""
    MAIN = [ev(0, "user", "go"), ev(2, "assistant", [{"type": "tool_use", "id": "b", "name": "Bash", "input": {}}]),
            ev(12, "user", [{"type": "tool_result", "tool_use_id": "b", "content": ""}]), ev(13, "assistant", text("An agent is on it.")),
            ev(33, "user", "<task-notification>"), ev(34, "assistant", text("Done.")),
            ev(44, "user", "thanks"), ev(45, "assistant", text("ok"))]     # 45 minutes, 10 of them the user's, 5 of writing

    def wrote(self, want, main, *agents, args=()):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(d + "/t/subagents")
            for name, events in [("t.jsonl", main)] + [("t/subagents/agent-%d.jsonl" % n, e) for n, e in enumerate(agents)]:
                with open(d + "/" + name, "w") as f:
                    f.write("".join(json.dumps(e) + "\n" for e in events))
            out = subprocess.run([sys.executable, SCRIPT, d + "/t.jsonl", *args], capture_output=True, text=True, check=True).stdout
        lines = out.splitlines()
        minutes, share = want.split()
        self.assertEqual(lines[next(i for i, x in enumerate(lines) if x.startswith("user = ")) + 1],
                         "nobody wrote %s (%s of the time without the user)" % (minutes, share), out)
        self.assertTrue(lines[-1].startswith("dev-flow-log: ") and lines[-1].endswith("; nobody wrote %s (%s)" % (minutes, share)), lines[-1])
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
        self.wrote("27:00 77%", self.MAIN, [
            ev(13, "user", "do it"), ev(15, "assistant", [{"type": "tool_use", "id": "h", "name": "SubagentHandback", "input": {}}]),
            ev(15, "user", [{"type": "tool_result", "tool_use_id": "h", "content": ""}]), ev(28, "user", "fix this"), ev(29, "assistant", text("a"))])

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
        self.wrote("0:00 0%", [ev(0, "user", "go")])
        self.wrote("0:00 0%", [ev(0, "assistant", text("Which one?")), ev(10, "user", "the first")])

    def test_rows_of_an_agent_in_the_conversation_and_an_agents_own_transcript(self):
        side = [dict(e, isSidechain=True) for e in (ev(20, "user", "x"), ev(25, "assistant", text("y")))]
        self.wrote("30:00 86%", self.MAIN[:4] + side + self.MAIN[4:])
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(d + "/subagents")
            with open(d + "/subagents/agent-1.jsonl", "w") as f:
                f.write("".join(json.dumps(dict(e, isSidechain=True)) + "\n" for e in self.MAIN))
            out = subprocess.run([sys.executable, SCRIPT, d + "/subagents/agent-1.jsonl"], capture_output=True, text=True, check=True).stdout
        self.assertIn("nobody wrote 30:00 (86% of the time without the user)", out)


if __name__ == "__main__":
    unittest.main()
