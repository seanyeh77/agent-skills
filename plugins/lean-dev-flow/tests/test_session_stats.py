#!/usr/bin/env python3
"""python3 test_session_stats.py: where the time goes, on a made-up transcript."""
import datetime, json, os, subprocess, sys, tempfile, unittest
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


class Lanes(unittest.TestCase):
    def test_the_steps_of_each_lane_come_from_the_files_lane_sh_leaves(self):
        at = lambda minute: datetime.datetime(2026, 1, 2, minute // 60, minute % 60, tzinfo=datetime.timezone.utc)
        env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
               "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
        with tempfile.TemporaryDirectory() as d:
            d = os.path.realpath(d)
            subprocess.run(["git", "init", "-q", d + "/r"], check=True, env=env)
            shas = []
            for minute in (10, 30, 50):
                subprocess.run(["git", "commit", "-q", "--allow-empty", "-m", "c"], cwd=d + "/r", check=True, env={**env, "GIT_COMMITTER_DATE": at(minute).isoformat()})
                shas.append(subprocess.run(["git", "rev-parse", "HEAD"], cwd=d + "/r", capture_output=True, text=True, check=True).stdout.strip())
            root = d + "/lanes"
            files = {"a/base": 0, "a/review-%s.md" % shas[0][:12]: 15, "a/review-%s.md" % shas[1][:12]: 36, "a/review-000000000000.md": 40,
                     "archive/b-20260102-000500/base": 5, "old/base": -600}
            for name, minute in files.items():
                os.makedirs(os.path.dirname(root + "/" + name), exist_ok=True)
                open(root + "/" + name, "w").close()
                os.utime(root + "/" + name, (at(0).timestamp() + minute * 60,) * 2)
            with open(root + "/merges.log", "w") as f:       # a fix after the second review was merged without another
                f.write("2026-01-02T00:55:00Z failed 60s a b\n2026-01-02T00:56:00Z failed 30s zz\n2026-01-02T01:00:00Z %s a %s 120s\n2026-01-02T00:20:00Z %s old %s\n" % (shas[2], shas[2][:12], shas[0], shas[0][:12]))
            with open(subprocess.run(["git", "rev-parse", "--absolute-git-dir"], cwd=d + "/r", capture_output=True, text=True).stdout.strip() + "/lean-dev-flow-lanes", "w") as f:
                f.write(root + "\n")
            since = datetime.datetime.fromtimestamp(at(0).timestamp() - 60).isoformat()
            r = subprocess.run([sys.executable, SCRIPT, "--lanes", "--since", since], cwd=d + "/r", capture_output=True, text=True)
            out = r.stdout.splitlines()
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertRegex(out[3], r"^  a +10:00 +11:00 +29:00 +8:00 +2:00  3 review\(s\), 1 failed merge\(s\) 1:00$")
            self.assertRegex(out[4], r"^  b +0:00 +0:00 +0:00 +0:00 +0:00  0 review\(s\), not merged, 1 failed merge\(s\) 1:00$")
            self.assertRegex(out[5], r"^  sum +10:00 +11:00 +29:00 +8:00 +2:00$")
            self.assertEqual(out[6], "merges that left lanes out: 2, 1:30")
            self.assertTrue(out[7].startswith("These are the times of files"), out[7:])      # no older archive: nothing said of one
            os.makedirs(root + "/archive/c-20250101-000000")
            os.makedirs(root + "/archive/d-20250101-000000")
            again = subprocess.run([sys.executable, SCRIPT, "--lanes", "--since", since], cwd=d + "/r", capture_output=True, text=True).stdout
            self.assertIn("\nnot listed: 2 removed lane(s) of an older lane.sh", again)
            out = subprocess.run([sys.executable, SCRIPT, "--lanes", root], cwd=d + "/r", capture_output=True, text=True, check=True).stdout
            self.assertRegex(out, r"(?m)^  old +610:00 +0:00 +0:00 +10:00 +0:00  0 review\(s\)$")          # an older merges.log: no seconds
            self.assertEqual(subprocess.run([sys.executable, SCRIPT, "--lanes"], cwd=d, capture_output=True, text=True).returncode, 1)


if __name__ == "__main__":
    unittest.main()
