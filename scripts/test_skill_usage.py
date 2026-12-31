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
    def run_on(self, events, side=(), *args, log=None, old=None):
        with tempfile.TemporaryDirectory() as root:
            for name, text in (("", log), (".old", old)):
                if text is not None:
                    with open(root + "/lean-dev-flow-hooks.log" + name, "w") as f:
                        f.write(text)
            os.makedirs(root + "/p/s/subagents")
            for path, evs in (("/p/s.jsonl", events), ("/p/s/subagents/agent-1.jsonl", side)):
                with open(root + path, "w") as f:
                    f.write("not json\n" + "".join(json.dumps(e) + "\n" for e in evs))
            return subprocess.run([sys.executable, HERE + "/skill_usage.py", "--root", root, *args],
                                  capture_output=True, text=True, check=True,
                                  env={**os.environ, "CLAUDE_CONFIG_DIR": root}).stdout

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
        ], [ev(5, "assistant", use("Read", file_path="/s/lean-dev-flow/references/acceptance.md")),
            ev(5, "assistant", use("Agent", prompt="lean-dev-flow/references/docs.md"))])
        self.assertIn("1 sessions; outside this repository 1 wrote project files, 0 of those loaded none", out)
        refs = len(os.listdir(HERE + "/../plugins/lean-dev-flow/skills/lean-dev-flow/references"))
        self.assertRegex(out, r"context +50k +before first write +refs 1/%d +check - +replies 1  read acceptance\n" % refs)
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
        for cwd in (os.path.dirname(HERE), "/tmp/x", "/c/scratchpad"):      # own development and tests
            self.assertIn("outside this repository 0 wrote", self.run_on([dict(e, cwd=cwd) for e in evs]))
        self.assertIn("1 wrote", self.run_on([dict(e, cwd="/work/tmp") for e in evs]))
        self.assertIn("0 sessions", self.run_on(evs, (), "--since", "2026-01-03"))

    def test_scripts_outside_this_repo(self):
        run = [ev(1, "assistant", use("Bash", command="python3 scripts/run_tests.py && bash ~/x/lane.sh new main a"), cwd="/work"),
               ev(2, "assistant", use("Bash", command="cat my_run_tests.py"))]
        out = self.run_on(run)
        self.assertRegex(out, r"scripts, sessions outside this repository: (\S+ \d+, )*lane.sh 1, ")
        self.assertRegex(out, r"run_tests.py 1\b")
        repo = os.path.dirname(HERE)
        out = self.run_on([dict(e, cwd=repo + "/plugins") for e in run])
        self.assertRegex(out, r"lane.sh 0\b")

    def test_hook_log(self):
        evs = [ev(1, "assistant", use("Write", file_path="/work/a.md"), 9000)]
        self.assertIn("lean-dev-flow hooks: no log yet", self.run_on(evs))
        log = ("2026-01-01T00:00:00Z wait_guard deny s1\n2026-01-03T00:00:00Z wait_guard deny s1\n"
               "2026-01-03T00:00:01Z plain_ask block s2\nbroken\n")
        self.assertIn("lean-dev-flow hooks: plain_ask block 1, wait_guard deny 2", self.run_on(evs, log=log))
        self.assertIn("plain_ask block 1, wait_guard deny 1", self.run_on(evs, (), "--since", "2026-01-02", log=log))
        self.assertIn("plain_ask block 2, wait_guard deny 3", self.run_on(evs, log="2026-01-04T00:00:00Z plain_ask block s3\n2026-01-04T00:00:00Z wait_guard deny s3\n", old=log))


if __name__ == "__main__":
    unittest.main()
