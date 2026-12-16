#!/usr/bin/env python3
"""python3 test_coordinator_guard.py: while a lane exists, the main conversation (and the lead agent) does not change
program files; documents, files outside the repository, shell commands, other agents and repositories without lanes are
left alone."""
import json, os, shutil, subprocess, sys, tempfile, unittest
os.environ["LEAN_DEV_FLOW_LOG"] = "off"   # the hooks run by these tests do not count as real use

HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "coordinator_guard.py")
ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull}
ENV.pop("LEAN_DEV_FLOW_COORDINATOR", None)


class Guard(unittest.TestCase):
    def setUp(self):
        self.top = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.top, True)
        self.repo, self.root = self.top + "/my repo", self.top + "/lanes/my-repo-abc123"
        os.makedirs(self.repo + "/src")
        subprocess.run(["git", "init", "-q", self.repo], check=True, env=ENV)
        os.makedirs(self.root + "/a/tree/src")
        with open(self.repo + "/.git/lean-dev-flow-lanes", "w") as f:
            f.write(self.root + "\n")

    def ask(self, tool, cwd=None, env=None, **args):
        call = {"tool_name": tool, "tool_input": args, "cwd": cwd or self.repo}
        for key in ("agent_id", "agent_type"):
            if key in args:
                call[key] = args.pop(key)
        r = subprocess.run([sys.executable, HOOK], input=json.dumps(call), capture_output=True, text=True,
                           env={**ENV, **(env or {})})
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        if not r.stdout:
            return None
        out = json.loads(r.stdout)["hookSpecificOutput"]
        self.assertEqual(out["permissionDecision"], "deny")
        return out["permissionDecisionReason"]

    def test_program_files_are_refused(self):
        for tool, key, path in (("Edit", "file_path", self.repo + "/src/x.ts"), ("Write", "file_path", self.repo + "/package.json"),
                                ("Edit", "file_path", self.root + "/a/tree/src/y.py"), ("Write", "file_path", "src/new.go"),
                                ("NotebookEdit", "notebook_path", self.repo + "/n.ipynb"),
                                ("Edit", "file_path", self.repo + "/src/../src/x.ts")):
            why = self.ask(tool, **{key: path})
            self.assertIsNotNone(why, path)
            self.assertIn("LEAN_DEV_FLOW_COORDINATOR=off", why)
        self.assertIsNotNone(self.ask("Edit", cwd=self.repo + "/src", file_path=self.repo + "/src/x.ts"))
        self.assertIsNotNone(self.ask("Edit", cwd=self.top, file_path=self.repo + "/src/x.ts"))   # found from the file

    def test_documents_and_other_places_are_left_alone(self):
        for path in (self.repo + "/README.md", self.repo + "/docs/plan.MD", self.root + "/a/tree/notes.txt",
                     self.root + "/a/review-0123456789ab.md", self.root + "/a/state.json", self.top + "/elsewhere/x.py",
                     "/etc/x.conf", ""):
            self.assertIsNone(self.ask("Write", file_path=path), path)
        self.assertIsNone(self.ask("Read", file_path=self.repo + "/src/x.ts"))

    def test_shell_commands_are_never_judged_by_their_text(self):
        heredoc = "cat > /tmp/x.sh <<'EOF'\ngit merge lane-a\nsed -i s/a/b/ f\nEOF"
        for c in ("git merge lane-a", "git merge --no-ff lane-a", "git -C '/a b' merge lane-b", "sed -i 's/a/b/' src/x.ts",
                  "sed --in-place -e s/a/b/ f", heredoc, "git log --grep 'git merge or sed -i'", ""):
            self.assertIsNone(self.ask("Bash", command=c), c)
        self.assertIsNotNone(self.ask("Edit", file_path=self.repo + "/src/x.ts"))   # the same lane still refuses edits

    def test_only_while_a_lane_exists(self):
        shutil.rmtree(self.root + "/a")
        self.assertIsNone(self.ask("Edit", file_path=self.repo + "/src/x.ts"))
        os.makedirs(self.root + "/a/tree")
        os.remove(self.repo + "/.git/lean-dev-flow-lanes")
        self.assertIsNone(self.ask("Edit", file_path=self.repo + "/src/x.ts"))
        self.assertIsNone(self.ask("Edit", cwd=self.top, file_path=self.top + "/x.ts"))   # not a repository

    def test_agents_and_the_switch(self):
        self.assertIsNone(self.ask("Edit", file_path=self.repo + "/src/x.ts", agent_id="a1"))
        self.assertIsNone(self.ask("Edit", file_path=self.repo + "/src/x.ts", agent_id="a1", agent_type="lean-dev-flow:implementer"))
        self.assertIsNone(self.ask("Edit", file_path=self.repo + "/src/x.ts", agent_id="a1", agent_type="general-purpose"))
        why = self.ask("Edit", file_path=self.repo + "/src/x.ts", agent_id="a1", agent_type="lean-dev-flow:lead")
        self.assertIsNotNone(why)                                         # the lead stands in for the coordinator
        self.assertIsNone(self.ask("Write", file_path=self.repo + "/docs/plan.md", agent_id="a1", agent_type="lean-dev-flow:lead"))
        for off in ("off", "0", "false", "OFF"):
            self.assertIsNone(self.ask("Edit", file_path=self.repo + "/src/x.ts", env={"LEAN_DEV_FLOW_COORDINATOR": off}))
        self.assertIsNotNone(self.ask("Edit", file_path=self.repo + "/src/x.ts", env={"LEAN_DEV_FLOW_COORDINATOR": "on"}))
        for stdin in ("not json", "{}", "[]"):
            r = subprocess.run([sys.executable, HOOK], input=stdin, capture_output=True, text=True, env=ENV)
            self.assertEqual((r.returncode, r.stdout), (0, ""))


if __name__ == "__main__":
    unittest.main()
