#!/usr/bin/env python3
"""python3 test_missed.py: the Stop hook as Claude Code calls it, on transcripts made here."""
import json, os, shutil, subprocess, tempfile, unittest

HOOKS = os.path.dirname(os.path.abspath(__file__))


def user(kind, **more):
    return {"type": "user", "isSidechain": False, "origin": {"kind": kind}, "message": {"content": "x"}, **more}


def tool(name, **more):
    return {"type": "assistant", "isSidechain": False, "message": {"content": [{"type": "tool_use", "name": name, "input": {}}]}, **more}


RESULT = {"type": "user", "isSidechain": False, "message": {"content": [{"type": "tool_result", "content": '"origin"'}]}}
TEXT = {"type": "assistant", "isSidechain": False, "message": {"content": [{"type": "text", "text": 'say "tool_use" PushNotification'}]}}
HUMAN, WOKEN, PEER, PUSH = user("human"), user("task-notification"), user("peer", isMeta=True), tool("PushNotification")
SCHEDULED = {"type": "user", "isSidechain": False, "isMeta": True, "promptSource": "system", "message": {"content": "x"}}
COMMAND = {"type": "user", "isSidechain": False, "message": {"content": "<command-name>/x</command-name>"}}
FEEDBACK = {"type": "user", "isSidechain": False, "isMeta": True, "message": {"content": 'Stop hook feedback: "origin"'}}


def queued(kind):        # what came in while Claude worked
    return {"type": "attachment", "isSidechain": False, "attachment": {"type": "queued_command", "prompt": "x", "origin": {"kind": kind}}}


ASKED = tool("AskUserQuestion")


class Missed(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)

    def asks(self, *rows, raw="", env=None, drop=(), **call):
        path = self.dir + "/t.jsonl"
        with open(path, "w") as f:
            f.write("".join(json.dumps(r) + "\n" for r in rows) + raw)
        call = {"hook_event_name": "Stop", "stop_hook_active": False, "background_tasks": [], "session_crons": [], "transcript_path": path, **call}
        with open(os.path.join(HOOKS, "hooks.json")) as f:
            command = json.load(f)["hooks"]["Stop"][0]["hooks"][0]["command"]
        e = {k: v for k, v in os.environ.items() if not k.startswith("NOTIFY_WHEN_NEEDED")}
        r = subprocess.run(["sh", "-c", command], input=json.dumps({k: v for k, v in call.items() if k not in drop}), capture_output=True,
                           text=True, env={**e, "CLAUDE_PLUGIN_ROOT": os.path.dirname(HOOKS), **(env or {})}, timeout=10)
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        if r.stdout:
            d = json.loads(r.stdout)
            self.assertEqual(d["decision"], "block")
            self.assertIn("PushNotification", d["reason"])
        return bool(r.stdout)

    def test_asks_after_background_work_when_nothing_was_sent(self):
        for rows in ((HUMAN, TEXT, WOKEN, RESULT, TEXT), (HUMAN, PEER, TEXT), (HUMAN, WOKEN, WOKEN, tool("Bash"), RESULT),
                     (HUMAN, WOKEN, PUSH, HUMAN, TEXT, WOKEN, TEXT),                    # sent for what the user asked before
                     (HUMAN, WOKEN, {**PUSH, "isSidechain": True}), (HUMAN, WOKEN, queued("task-notification")), (HUMAN, WOKEN, FEEDBACK),
                     (HUMAN, WOKEN, PUSH, queued("human"), WOKEN), (HUMAN, WOKEN, PUSH, COMMAND, WOKEN), (HUMAN, WOKEN, PUSH, ASKED, RESULT, WOKEN),
                     (HUMAN, SCHEDULED, WOKEN)):
            self.assertTrue(self.asks(*rows), rows)

    def test_silent_when_it_is_not_needed(self):
        for rows in ((HUMAN, TEXT), (HUMAN, WOKEN, TEXT, HUMAN, TEXT), (HUMAN, WOKEN, PUSH, RESULT, TEXT), (HUMAN, WOKEN, PUSH, TEXT, WOKEN, TEXT),
                     (HUMAN, WOKEN, ASKED, RESULT), (HUMAN, SCHEDULED), (HUMAN, WOKEN, SCHEDULED),
                     (HUMAN, WOKEN, queued("human"), TEXT), (HUMAN, WOKEN, COMMAND), (HUMAN, queued("task-notification")), (HUMAN, {**WOKEN, "isSidechain": True}), ()):
            self.assertFalse(self.asks(*rows), rows)
        self.assertFalse(self.asks(HUMAN, WOKEN, background_tasks=[{"id": "a", "status": "running"}]))
        self.assertFalse(self.asks(HUMAN, WOKEN, stop_hook_active=True))                # asked already: never twice in a row
        self.assertFalse(self.asks(HUMAN, WOKEN, env={"NOTIFY_WHEN_NEEDED": "off"}))

    def test_silent_when_anything_is_unexpected(self):
        for drop in ("background_tasks", "stop_hook_active", "transcript_path"):
            self.assertFalse(self.asks(HUMAN, WOKEN, drop=(drop,)), drop)
        self.assertFalse(self.asks(HUMAN, WOKEN, raw='{"origin": broken\n'))
        self.assertFalse(self.asks(HUMAN, WOKEN, transcript_path=self.dir + "/none"))


if __name__ == "__main__":
    unittest.main()
