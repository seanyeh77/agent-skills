#!/usr/bin/env python3
"""skill_usage.py on made-up transcripts."""
import json, os, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))


def ev(n, kind, content, context=0, **more):
    m = {"content": content}
    if context:
        m["usage"] = {"input_tokens": 1000, "cache_read_input_tokens": context - 1000}
    return dict({"timestamp": "2026-01-02T00:00:%02dZ" % n, "type": kind, "message": m}, **more)


def use(name, **i):
    return [{"type": "tool_use", "id": "x", "name": name, "input": i}]


class Usage(unittest.TestCase):
    def run_on(self, events, side=(), *args):
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(root + "/p/s/subagents")
            for path, evs in (("/p/s.jsonl", events), ("/p/s/subagents/agent-1.jsonl", side)):
                with open(root + path, "w") as f:
                    f.write("not json\n" + "".join(json.dumps(e) + "\n" for e in evs))
            return subprocess.run([sys.executable, HERE + "/skill_usage.py", "--root", root, *args],
                                  capture_output=True, text=True, check=True).stdout

    def test_load_before_write(self):
        out = self.run_on([
            ev(1, "user", "SECRET request"),
            ev(2, "assistant", use("Write", file_path="/tmp/x"), 40000),
            ev(3, "assistant", use("Skill", skill="lean-dev-flow:lean-dev-flow"), 50000),
            ev(4, "user", [{"type": "tool_result", "tool_use_id": "x", "content": "ok"}]),
            ev(5, "assistant", use("Edit", file_path="/work/a.py"), 60000),
            ev(6, "user", "SECRET correction"),
            ev(7, "user", "<task-notification>done"),
            ev(8, "user", "injected", isMeta=True),
        ], [ev(5, "assistant", use("Read", file_path="/s/lean-dev-flow/references/maintain.md")),
            ev(5, "assistant", use("Agent", prompt="lean-dev-flow/references/docs.md"))])
        self.assertIn("1 sessions, 1 wrote project files, 0 of those loaded none", out)
        refs = len(os.listdir(HERE + "/../plugins/lean-dev-flow/skills/lean-dev-flow/references"))
        self.assertRegex(out, r"context +50k +before first write +refs 1/%d +check - +replies 1\n" % refs)
        self.assertNotIn("SECRET", out)

    def test_late_typed_load_and_check(self):
        out = self.run_on([
            ev(1, "assistant", use("Write", file_path="/work/a.md"), 9000),
            ev(2, "user", "<command-name>/slidev-decks</command-name>"),
            ev(3, "assistant", use("Bash", command="python3 s/check_slides.py deck"), 9000),
        ])
        self.assertRegex(out, r"after first write +refs \S+ +check 1 +replies 0\n")

    def test_shell_write_counts(self):
        load = ev(2, "assistant", use("Skill", skill="lean-dev-flow"), 9000)
        self.assertIn("after first write", self.run_on([ev(1, "assistant", use("Bash", command="sed -i s/a/b/ x.py")), load]))
        self.assertIn("before first write", self.run_on([ev(1, "assistant", use("Bash", command="sed -i s/a/b/ /tmp/x")), load]))

    def test_not_loaded_and_since(self):
        evs = [ev(1, "assistant", use("Write", file_path="/work/a.md"), 9000)]
        self.assertIn("1 of those loaded none", self.run_on(evs))
        self.assertIn("0 sessions", self.run_on(evs, (), "--since", "2026-01-03"))


if __name__ == "__main__":
    unittest.main()
