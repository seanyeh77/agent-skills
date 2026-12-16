#!/usr/bin/env python3
"""python3 test_context_nudge.py: the hook as Claude Code calls it, with good, broken and empty transcripts."""
import json, os, subprocess, sys, tempfile, unittest
os.environ["LEAN_DEV_FLOW_LOG"] = "off"   # the hooks run by these tests do not count as real use

HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "context_nudge.py")


def reply(n, **more):
    return json.dumps({"type": "assistant", "message": {"usage": {"input_tokens": 2, "cache_read_input_tokens": n - 2}}, **more})


class Nudge(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.log = os.path.join(self.dir.name, "t.jsonl")

    def call(self, *lines, setting="", stdin=None, **more):
        with open(self.log, "wb") as f:
            f.write(b"\n".join(x if isinstance(x, bytes) else x.encode() for x in lines))
        stdin = stdin if stdin is not None else json.dumps({"session_id": "s1", "transcript_path": self.log, **more})
        r = subprocess.run([sys.executable, HOOK], input=stdin, capture_output=True, text=True,
                           env={**os.environ, "TMPDIR": self.dir.name, "LEAN_DEV_FLOW_CONTEXT": setting})
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        return json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"] if r.stdout else ""

    def test_once_per_size(self):
        self.assertEqual(self.call(reply(150_000)), "")
        self.assertEqual(self.call(reply(249_999)), "")
        said = self.call(reply(250_000))
        self.assertIn("250k", said)
        self.assertIn("lane.sh status", said)
        self.assertIn("路徑給使用者", said)
        self.assertNotIn("狀態檔", said)
        self.assertEqual(self.call(reply(300_000)), "")

    def test_several_sizes(self):
        self.assertIn("160k", self.call(reply(160_000), setting="150000,250000"))
        self.assertEqual(self.call(reply(200_000), setting="150000,250000"), "")
        self.assertIn("260k", self.call(reply(260_000), setting="150000,250000"))

    def test_again_after_a_compaction(self):
        self.assertTrue(self.call(reply(260_000)))
        self.assertEqual(self.call(reply(40_000)), "")
        self.assertIn("255k", self.call(reply(255_000)))

    def test_only_the_last_reply_of_the_main_conversation_counts(self):
        self.assertEqual(self.call(reply(400_000), reply(20_000)), "")
        self.assertEqual(self.call(reply(20_000), reply(400_000, isSidechain=True)), "")
        self.assertEqual(self.call(reply(400_000), agent_id="a1"), "")
        zeros = json.dumps({"type": "assistant", "message": {"usage": {"input_tokens": 0}}})
        self.assertTrue(self.call(reply(400_000), zeros))

    def test_long_transcript_with_a_cut_line(self):
        self.assertTrue(self.call(b"x" * 3_000_000, reply(260_000), '{"type":"user"}'))

    def test_quiet_on_anything_unexpected(self):
        for lines in ((), ("",), ("not json \"usage\"",), (b"\xff\xfe\"usage\"",), ('["usage"]',), ('{"type":"assistant","message":"usage"}',),
                      ('{"type":"assistant","message":{"usage":"many"}}',), ('{"type":"assistant","message":{"usage":{"input_tokens":"9"}}}',)):
            self.assertEqual(self.call(*lines), "", lines)
        for stdin in ("", "{", "[]", "{}", '{"session_id":"s","transcript_path":"/nonexistent"}', '{"session_id":null,"transcript_path":null}'):
            self.assertEqual(self.call(reply(400_000), stdin=stdin), "", stdin)

    def test_setting(self):
        self.assertEqual(self.call(reply(400_000), setting="off"), "")
        self.assertEqual(self.call(reply(400_000), setting="lots"), "")
        self.assertTrue(self.call(reply(60_000), setting="50000"))


if __name__ == "__main__":
    unittest.main()
