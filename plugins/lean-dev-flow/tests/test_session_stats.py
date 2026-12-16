#!/usr/bin/env python3
"""python3 test_session_stats.py: where the time goes, on a made-up transcript."""
import json, os, subprocess, sys, tempfile, unittest
os.environ["LEAN_DEV_FLOW_LOG"] = "off"   # the hooks run by these tests do not count as real use

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills", "lean-dev-flow", "scripts", "session_stats.py")


def ev(minute, kind, content, **more):
    return dict({"timestamp": "2026-01-02T00:%02d:00Z" % minute, "type": kind, "message": {"id": str(minute), "content": content}}, **more)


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
        env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
               "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com", "GIT_COMMITTER_DATE": "2026-01-02T00:20:00Z"}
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
            with open(d + "/t/subagents/agent-4.jsonl", "w") as f:
                f.write(json.dumps({"timestamp": "2026-01-02T00:05:00Z", "message": "another format"}) + "\n")
            subprocess.run("git init -q r && cd r && git commit -q --allow-empty -m 0 && git tag base && "
                           "for i in 1 2 3; do echo $i > f; git add f; git commit -qm $i; done", shell=True, cwd=d, env=env, check=True)

            def stats(*args):
                return subprocess.run([sys.executable, SCRIPT, d + "/t.jsonl", *args], cwd=d + "/r", capture_output=True, text=True, check=True).stdout
            out = stats("--git", "base")
            self.assertIn("agents: 2, 11:00 of work", out)
            self.assertIn("not counted, started after the last commit: 3", out)
            self.assertRegex(out, r"10:00 +0k to +0k +300 +0 x = +0 +0  the long one  <- ended last")
            self.assertIn("tokens: 10 written", out)            # the last row of a message counts, not the sum of its rows
            self.assertIn("context at the first answer: 1011", out)
            self.assertIn("1 of 2 answers above 150k", out)
            self.assertIn("same file: a.py 2x\n", out)
            self.assertIn("3 or more commits: f 3x", out)
            self.assertIn("not read: agent-4.jsonl", out)
            self.assertIn("--git nothing: fatal", stats("--git", "nothing"))
            self.assertIn("agents: 3,", stats())
            last = out.splitlines()[-1]
            self.assertTrue(last.startswith("dev-flow-log: wall 30:00 = model "), last)
            for part in ("agents 2", "cache read 0.20M", "coordinator context median 200011"):
                self.assertIn(part, last)
            self.assertNotIn("per task", last)
            self.assertIn("; per task 0.10M cache read", stats("--git", "base", "--tasks", "2").splitlines()[-1])


if __name__ == "__main__":
    unittest.main()
