#!/usr/bin/env python3
"""python3 test_session_stats.py: where the time goes, on a made-up transcript."""
import json, os, subprocess, sys, tempfile, unittest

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


if __name__ == "__main__":
    unittest.main()
