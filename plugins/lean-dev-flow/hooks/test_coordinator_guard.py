#!/usr/bin/env python3
"""python3 test_coordinator_guard.py: while a lane exists, the main conversation does not change program files or merge
by hand; documents, files outside the repository, agents and repositories without lanes are left alone."""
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
        if "agent_id" in args:
            call["agent_id"] = args.pop("agent_id")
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

    def test_manual_merges_and_in_place_edits_are_refused(self):
        for c in ("git merge lane-a", "git merge --no-ff lane-a", "cd x && git -C '/a b' merge lane-b", "git -c x=y merge lane-a",
                  "git merge --continue", "sed -i 's/a/b/' src/x.ts", "sed -Ei 's/a/b/' f", "sed -i.bak s/a/b/ f",
                  "sed --in-place -e s/a/b/ f", "true; sed -i '' x f"):
            self.assertIsNotNone(self.ask("Bash", command=c), c)

    def test_other_commands_are_left_alone(self):
        for c in ("git merge --ff-only lane-a", "git merge --abort", "git merge-base --is-ancestor a b", "git mergetool",
                  "bash lane.sh merge a", "lane.sh merge --no-review typo a", "sed -n '1,5p' f", "cat f | sed 's/i/j/'",
                  "git log --merges", "git merge --ff-only x && git log", ""):
            self.assertIsNone(self.ask("Bash", command=c), c)

    def test_only_while_a_lane_exists(self):
        shutil.rmtree(self.root + "/a")
        self.assertIsNone(self.ask("Edit", file_path=self.repo + "/src/x.ts"))
        self.assertIsNone(self.ask("Bash", command="git merge lane-a"))
        os.makedirs(self.root + "/a/tree")
        os.remove(self.repo + "/.git/lean-dev-flow-lanes")
        self.assertIsNone(self.ask("Edit", file_path=self.repo + "/src/x.ts"))
        self.assertIsNone(self.ask("Edit", cwd=self.top, file_path=self.top + "/x.ts"))   # not a repository

    def test_agents_and_the_switch(self):
        self.assertIsNone(self.ask("Edit", file_path=self.repo + "/src/x.ts", agent_id="a1"))
        self.assertIsNone(self.ask("Bash", command="git merge lane-a", agent_id="a1"))
        for off in ("off", "0", "false", "OFF"):
            self.assertIsNone(self.ask("Edit", file_path=self.repo + "/src/x.ts", env={"LEAN_DEV_FLOW_COORDINATOR": off}))
        self.assertIsNotNone(self.ask("Edit", file_path=self.repo + "/src/x.ts", env={"LEAN_DEV_FLOW_COORDINATOR": "on"}))
        for stdin in ("not json", "{}", "[]"):
            r = subprocess.run([sys.executable, HOOK], input=stdin, capture_output=True, text=True, env=ENV)
            self.assertEqual((r.returncode, r.stdout), (0, ""))


if __name__ == "__main__":
    unittest.main()
