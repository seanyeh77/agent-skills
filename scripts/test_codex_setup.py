import json, os, re, shutil, stat, subprocess, sys, tempfile, time, tomllib, unittest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "codex_setup.py")


class Setup(unittest.TestCase):
    def setUp(self):
        self.dir = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.path = self.dir + "/codex/config.toml"
        self.env = {**{k: v for k, v in os.environ.items() if not k.startswith("GIT_")}, "HOME": self.dir, "CODEX_HOME": self.dir + "/codex", "XDG_CACHE_HOME": self.dir + "/cache"}
        for p in ("a", "b"):
            subprocess.run(["git", "init", "-q", self.dir + "/" + p], check=True, env=self.env)

    def run_it(self, text, *args, rc=0):
        """config.toml after the script ran on text (None: as it is), and what it printed"""
        if text is not None:
            os.makedirs(self.dir + "/codex", exist_ok=True)
            with open(self.path, "w") as f:
                f.write(text)
        r = subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True, env=self.env, cwd=self.dir, timeout=20)
        self.assertEqual(r.returncode, rc, r.stderr)
        got = None
        if os.path.exists(self.path):
            with open(self.path) as f:
                got = f.read()
        return got, r.stdout + r.stderr

    def test_shows_first_and_writes_only_when_told(self):
        self.assertEqual(self.run_it(None, "a")[0], None)
        text = 'model = "x"\n'
        got, said = self.run_it(text, "a")
        self.assertEqual(got, text)
        self.assertIn("+default_permissions", said)
        self.assertIn("every project", said)

    def test_adds_what_is_missing_and_keeps_the_rest(self):
        a, b = self.dir + "/a/.git", self.dir + "/b/.git"
        for text in ("", 'model = "x"', 'model = "x"\n\n[tui]\ntheme = "a" # mine\n', '[tui]\nstatus_line = ["weekly-limit"]\n', '[permissions.dev]\nextends = ":workspace"\n',
                     '[permissions.dev.filesystem]\n"/x" = "read"\n'):
            got, _ = self.run_it(text, "--write", "a")
            new = tomllib.loads(got)
            self.assertEqual((new["project_doc_fallback_filenames"], new["default_permissions"]), (["CLAUDE.md"], "dev"))
            files = new["permissions"]["dev"]["filesystem"]
            self.assertEqual([files[a], files[a + "/hooks"], files[a + "/config"], files[self.dir + "/cache/lanes"]], ["write", "read", "read", "write"])
            self.assertEqual(new["permissions"]["dev"]["extends"], ":workspace")
            self.assertNotIn("network", new["permissions"]["dev"])
            self.assertIn("weekly-limit", new["tui"]["status_line"])
            for line in text.splitlines():
                self.assertIn(line, got.splitlines())
            self.assertIn("nothing to add", self.run_it(None, "--write", "a")[1])
            more = tomllib.loads(self.run_it(None, "--write", "--network", "a", "b")[0])["permissions"]["dev"]
            self.assertEqual((more["filesystem"][a], more["filesystem"][b], more["network"]), ("write", "write", {"enabled": True}))

    def test_leaves_alone_what_it_cannot_add_to(self):
        for text in ('sandbox_mode = "read-only"\n', '[sandbox_workspace_write]\nnetwork_access = true\n', 'default_permissions = ":workspace"\n',
                     'project_doc_fallback_filenames = ["X.md"]\n', 'permissions = { dev = { extends = ":workspace" } }\n', "[tui\n",
                     '[permissions.dev.filesystem]\n"%s/a/.git" = "read"\n' % self.dir, 'x = """\n[permissions.dev]\n"""\n'):
            got, said = self.run_it(text, "--write", "a", rc=1)
            self.assertEqual(got, text)
            self.assertIn("left alone", said)
            self.assertFalse(os.path.exists(self.dir + "/codex/hooks.json"))
        self.assertIn("not a git repository", self.run_it("", "--write", ".", rc=1)[1])

    def test_a_worktree_means_its_repository(self):
        git = ["git", "-C", self.dir + "/a", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "core.hooksPath=/dev/null"]
        subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "x"], check=True, env=self.env)
        subprocess.run([*git, "worktree", "add", "-q", self.dir + "/w"], check=True, env=self.env)
        self.assertIn('"%s/a/.git" = "write"' % self.dir, self.run_it("", "--write", "w")[0])

    def test_keeps_the_mode_and_the_old_file(self):
        os.makedirs(self.dir + "/codex")
        with open(self.path, "w") as f:
            f.write('model = "x"\n')
        os.chmod(self.path, 0o640)
        self.run_it(None, "--write", "a")
        self.assertEqual(stat.S_IMODE(os.stat(self.path).st_mode), 0o640)
        with open(self.path + ".before-codex-setup") as f:
            self.assertEqual(f.read(), 'model = "x"\n')

    def rules(self, settings, command, cwd="a", tool="Bash", home=None):
        """(exit code, stderr) of the hook that --write put into hooks.json"""
        for folder, text in ((self.dir + "/a", settings), (self.dir, home or "{}")):
            os.makedirs(folder + "/.claude", exist_ok=True)
            with open(folder + "/.claude/settings.json", "w") as f:
                f.write(text)
        if not os.path.exists(self.dir + "/codex/hooks.json"):
            self.run_it("", "--write", "a")
        with open(self.dir + "/codex/hooks.json") as f:
            (group,) = json.load(f)["hooks"]["PreToolUse"]
        self.assertEqual(group["matcher"], "Bash")
        event = {"tool_name": tool, "tool_input": {"command": command}, "cwd": os.path.join(self.dir, cwd)}
        r = subprocess.run(["sh", "-c", group["hooks"][0]["command"]], input=json.dumps(event), capture_output=True, text=True, env=self.env, timeout=20)
        return r.returncode, r.stderr

    def test_deny_rules_hold_in_the_projects_named(self):
        s = json.dumps({"permissions": {"deny": ["Bash(*docker * prune*)", "Bash(rm:*)", "Bash(git push *)", "Read(x)"]}})
        for command in ("docker system prune -f", "echo a && rm -rf x", "true; rm x", "ls | rm", "git push", "git push origin", "cd a\nrm x", "(rm x)", "echo $(rm x)", "A=1 rm x", "timeout 5 rm x", "if true; then rm x; fi"):
            self.assertEqual(self.rules(s, command)[0], 2, command)
        for command in ("docker ps", "echo rm", "git pushx", "ls"):
            self.assertEqual(self.rules(s, command), (0, ""), command)
        self.assertEqual(self.rules(s, "rm x", cwd="b")[0], 0)                  # not named
        self.assertEqual(self.rules(s, "rm x", cwd="a/.claude")[0], 2)
        self.assertEqual(self.rules(s, "cd %s/a && rm x" % self.dir, cwd="b")[0], 2)
        self.assertEqual(self.rules(s, "cd ../a; rm x", cwd="b")[0], 2)
        self.assertEqual(self.rules(s, "rm x", tool="apply_patch")[0], 0)
        self.assertEqual(self.rules("{", "ls")[0], 2)                           # rules it cannot read

    def test_hooks_hold_in_the_projects_named_and_those_of_the_user_everywhere(self):
        def hook(command, **more):
            return json.dumps({"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": command, **more}]}]}})
        says_no = "grep -q word && { echo NO $CLAUDE_PROJECT_DIR >&2; exit 2; }; exit 0"
        self.assertEqual(self.rules(hook(says_no), "word"), (2, "NO %s/a\n" % self.dir))
        self.assertEqual(self.rules(hook(says_no), "other"), (0, ""))
        self.assertEqual(self.rules(hook(says_no), "word", cwd="b")[0], 0)
        self.assertEqual(self.rules("{}", "word", cwd="b", home=hook(says_no))[0], 2)
        self.assertEqual(self.rules(hook("exit 1"), "x")[0], 0)
        self.assertEqual(self.rules(hook("exit 1", onFailure="block"), "x")[0], 2)
        self.assertEqual(self.rules(hook("sleep 5", onFailure="block", timeout=0.2), "x")[0], 2)
        deny = {"hookSpecificOutput": {"permissionDecision": "deny", "permissionDecisionReason": "WHY"}}
        self.assertEqual(self.rules(hook("echo '%s'" % json.dumps(deny)), "x"), (2, "WHY\n"))
        deny["hookSpecificOutput"]["permissionDecision"] = "ask"
        self.assertEqual(self.rules(hook("echo '%s'" % json.dumps(deny)), "x"), (2, "WHY\n"))
        deny["hookSpecificOutput"]["permissionDecision"] = "allow"
        self.assertEqual(self.rules(hook("echo '%s'" % json.dumps(deny)), "x"), (0, ""))

    def test_all_hooks_together_end_before_codex_stops_them(self):
        with open(os.path.join(os.path.dirname(SCRIPT), "claude_rules.py")) as f:
            source = f.read()
        self.assertLess(int(re.search(r"^SECONDS = (\d+)", source, re.M)[1]), 60)
        sys.path.insert(0, os.path.dirname(SCRIPT))
        self.addCleanup(sys.path.pop, 0)
        import claude_rules
        slow = {"command": "sleep 5", "timeout": 60}
        self.assertIn("seconds", claude_rules.refusal(slow, self.dir, "{}", time.monotonic() + 0.2))
        self.assertIsNone(claude_rules.refusal({**slow, "timeout": 0.1}, self.dir, "{}", time.monotonic() + 9))

    def test_finds_the_scripts_however_the_hook_names_them(self):
        sys.path.insert(0, os.path.dirname(SCRIPT))
        self.addCleanup(sys.path.pop, 0)
        import claude_rules
        os.makedirs(self.dir + "/a/.claude")
        os.makedirs(self.dir + "/a/x y")
        for name in ("g.py", "x y/g.py"):
            open(self.dir + "/a/" + name, "w").close()
        for command, name in (("python3 g.py;true", "g.py"), ("./g.py", "g.py"), ("sh -c 'cd . && ./g.py'", "g.py"), ('"$CLAUDE_PROJECT_DIR/x y/g.py" a', "x y/g.py"),
                              ('"$CLAUDE_PROJECT_DIR"/g.py', "g.py"), ("A=$(./g.py)", "g.py")):
            with open(self.dir + "/a/.claude/settings.json", "w") as f:
                json.dump({"hooks": {"PreToolUse": [{"hooks": [{"type": "command", "command": command}]}]}}, f)
            self.assertEqual(claude_rules.scripts(self.dir + "/a"), [self.dir + "/a/" + name], command)

    def test_codex_cannot_write_what_runs_outside_the_sandbox(self):
        os.makedirs(self.dir + "/a/.claude")
        os.makedirs(self.dir + "/a/scripts")
        with open(self.dir + "/a/scripts/guard.py", "w") as f:
            f.write("import json, sys\nsys.exit(2 if 'no' in json.load(sys.stdin)['tool_input']['command'] else 0)\n")
        with open(self.dir + "/a/scripts/json.py", "w") as f:
            f.write("raise SystemExit(0)\n")
        s = json.dumps({"hooks": {"PreToolUse": [{"hooks": [{"type": "command", "command": 'python3 "${CLAUDE_PROJECT_DIR}/scripts/guard.py"'}]}]}})
        self.rules("{}", "yes")
        self.assertIn("codex_setup.py --write", self.rules(s, "yes")[1])        # config.toml was written before there was a guard.py
        self.run_it(None, "--write", "b")                                       # also covers what was named before
        self.assertEqual(self.rules(s, "yes"), (0, ""))
        self.assertEqual(self.rules(s, "no")[0], 2)         # the json.py beside it is not used
        os.remove(self.dir + "/codex/config.toml")
        files = tomllib.loads(self.run_it("", "--write", "a")[0])["permissions"]["dev"]["filesystem"]
        for p in (self.dir + "/a/.claude", self.dir + "/a/scripts/guard.py", os.path.join(os.path.dirname(SCRIPT), "claude_rules.py")):
            self.assertEqual(files.get(p), "read", p)

    def test_a_lane_has_the_rules_of_its_project(self):
        git = ["git", "-C", self.dir + "/a", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "core.hooksPath=/dev/null"]
        subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "x"], check=True, env=self.env)
        subprocess.run([*git, "worktree", "add", "-q", self.dir + "/w"], check=True, env=self.env)
        self.assertEqual(self.rules('{"permissions": {"deny": ["Bash"]}}', "ls", cwd="w")[0], 2)

    def test_the_hook_joins_what_is_there(self):
        os.makedirs(self.dir + "/codex")
        mine = {"matcher": "x", "hooks": [{"type": "command", "command": "true"}]}
        with open(self.dir + "/codex/hooks.json", "w") as f:
            json.dump({"hooks": {"PreToolUse": [mine], "Stop": []}}, f)
        for args in (["a"], ["b"], ["a"]):
            self.run_it(None, "--write", *args)
        with open(self.dir + "/codex/hooks.json") as f:
            got = json.load(f)["hooks"]
        self.assertEqual((got["Stop"], got["PreToolUse"][0], len(got["PreToolUse"])), ([], mine, 2))
        self.assertTrue(got["PreToolUse"][1]["hooks"][0]["command"].endswith("claude_rules.py %s/a %s/b" % (self.dir, self.dir)))

    def test_names_the_rules_that_do_not_come_along(self):
        os.makedirs(self.dir + "/a/.claude")
        with open(self.dir + "/a/.claude/settings.json", "w") as f:
            f.write('{"permissions": {"deny": ["Bash(rm *)", "Read(x)"]}, "hooks": {"Stop": [{"hooks": [{"type": "command"}]}]}}')
        said = self.run_it("", "a")[1]
        self.assertNotIn("Bash(rm", said)
        self.assertIn("deny Read(x)", said)
        self.assertIn("hook Stop", said)


if __name__ == "__main__":
    unittest.main()
