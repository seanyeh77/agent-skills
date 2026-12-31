# reads: scripts/codex_setup.py scripts/claude_rules.py
import json, os, re, shutil, stat, subprocess, sys, tempfile, time, tomllib, unittest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "codex_setup.py")


class Setup(unittest.TestCase):
    def setUp(self):
        self.dir = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.path = self.dir + "/codex/config.toml"
        self.env = {**{k: v for k, v in os.environ.items() if not k.startswith("GIT_")}, "HOME": self.dir, "CODEX_HOME": self.dir + "/codex", "XDG_CACHE_HOME": self.dir + "/cache"}
        os.mkdir(self.dir + "/bin")
        self.env["PATH"] = self.dir + "/bin:" + os.environ["PATH"]
        self.fake_codex('echo "$1 $2 $3" >>"$(dirname "$0")/log"; shift 3; exec "$@"')
        for p in ("a", "b"):
            subprocess.run(["git", "init", "-q", self.dir + "/" + p], check=True, env=self.env)

    def fake_codex(self, does):
        with open(self.dir + "/bin/codex", "w") as f:
            f.write("#!/bin/sh\n%s\n" % does)
        os.chmod(self.dir + "/bin/codex", 0o755)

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
        with open(self.dir + "/codex/hooks.json") as f:
            self.assertIn("claude_rules.py %s/a\"" % self.dir, f.read())

    def test_keeps_the_mode_and_the_old_file(self):
        os.makedirs(self.dir + "/codex")
        with open(self.path, "w") as f:
            f.write('model = "x"\n')
        os.chmod(self.path, 0o640)
        self.run_it(None, "--write", "a")
        self.run_it(None, "--write", "b")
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
        for command in ("docker system prune -f", "echo a && rm -rf x", "true; rm x", "ls | rm", "git push", "git push origin", "git  push\tx", "sleep 1 & rm x", "nohup rm x", "{ rm x; }", "cd a\nrm x", "(rm x)", "echo $(rm x)", "A=1 rm x", "timeout 5 rm x", "if true; then rm x; fi"):
            self.assertEqual(self.rules(s, command)[0], 2, command)
        for command in ("docker ps", "echo rm", "rmdir d", "git pushx", "ls"):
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
        self.assertEqual(self.rules(hook("exit 1"), "x")[0], 2)
        self.assertEqual(self.rules(hook("exit 1", onFailure="block"), "x")[0], 2)
        self.assertEqual(self.rules(hook("sleep 5", onFailure="block", timeout=0.2), "x")[0], 2)
        deny = {"hookSpecificOutput": {"permissionDecision": "deny", "permissionDecisionReason": "WHY"}}
        self.assertEqual(self.rules(hook("echo '%s'" % json.dumps(deny)), "x"), (2, "WHY\n"))
        deny["hookSpecificOutput"]["permissionDecision"] = "ask"
        self.assertEqual(self.rules(hook("echo '%s'" % json.dumps(deny)), "x"), (2, "WHY\n"))
        deny["hookSpecificOutput"]["permissionDecision"] = "allow"
        self.assertEqual(self.rules(hook("echo '%s'" % json.dumps(deny)), "x"), (0, ""))

    def test_every_form_of_a_hook_that_refuses(self):
        def settings(hook, **group):
            return json.dumps({"hooks": {"PreToolUse": [{**group, "hooks": [{"type": "command", **hook}]}]}})
        no = {"command": "echo NO >&2; exit 2"}
        for group in ({}, {"matcher": ""}, {"matcher": "*"}, {"matcher": "Bash, Write"}, {"matcher": "Edit|Bash"}, {"matcher": "B.*"}):
            self.assertEqual(self.rules(settings(no, **group), "x"), (2, "NO\n"), group)
        self.assertEqual(self.rules(settings(no, matcher="Edit"), "x"), (0, ""))
        self.assertEqual(self.rules(settings({"command": "sh", "args": ["-c", "echo NO >&2; exit 2"]}), "x"), (2, "NO\n"))
        self.assertEqual(self.rules(settings({"command": """echo '{"decision":"block","reason":"R"}'"""}), "x"), (2, "R\n"))
        self.assertEqual(self.rules(settings({"command": """echo '{"continue":false,"stopReason":"S"}'"""}), "x"), (2, "S\n"))
        self.assertEqual(self.rules(settings({"command": """echo '{"decision":"block","reason":"R"}'; exit 1"""}), "x")[0], 2)
        start = time.monotonic()
        self.assertEqual(self.rules(settings({"command": "sleep 15 & wait", "timeout": 0.2, "onFailure": "block"}), "x")[0], 2)
        self.assertLess(time.monotonic() - start, 8)        # what the hook started does not hold it up

    def test_rules_of_the_user_and_of_the_local_settings(self):
        deny = '{"permissions": {"deny": ["Bash(rm *)"]}}'
        self.assertEqual(self.rules("{}", "rm x", cwd="b", home=deny)[0], 2)
        self.assertEqual(self.rules("{}", "rm x")[0], 0)
        with open(self.dir + "/a/.claude/settings.local.json", "w") as f:
            f.write(deny)
        self.assertEqual(self.rules("{}", "rm x")[0], 2)

    def test_a_link_stays_a_link_and_a_new_file_is_private(self):
        os.makedirs(self.dir + "/codex")
        with open(self.dir + "/real.toml", "wb") as f:
            f.write(b'model = "x"\r\n')
        os.symlink("../real.toml", self.path)
        self.run_it(None, "--write", "a")
        self.assertTrue(os.path.islink(self.path))
        with open(self.dir + "/real.toml", "rb") as f:
            got = f.read()
        self.assertIn(b"default_permissions", got)
        self.assertEqual(got.count(b"\n"), got.count(b"\r\n"))
        self.assertEqual(stat.S_IMODE(os.stat(self.dir + "/codex/hooks.json").st_mode), 0o600)

    def test_what_git_hooks_link_to_is_read_only(self):
        os.makedirs(self.dir + "/a/.githooks")
        open(self.dir + "/a/.githooks/pre-push", "w").close()
        os.makedirs(self.dir + "/a/.git/hooks", exist_ok=True)
        os.symlink("../../.githooks/pre-push", self.dir + "/a/.git/hooks/pre-push")
        self.assertIn('"%s/a/.githooks/pre-push" = "read"' % self.dir, self.run_it("", "--write", "a")[0])
        subprocess.run(["git", "-C", self.dir + "/b", "config", "core.hooksPath", ".husky"], check=True, env=self.env)
        os.makedirs(self.dir + "/b/.git/hooks", exist_ok=True)
        open(self.dir + "/b/old", "w").close()
        open(self.dir + "/outside", "w").close()
        os.symlink("../../old", self.dir + "/b/.git/hooks/pre-push")
        os.symlink(self.dir + "/outside", self.dir + "/b/.git/hooks/pre-commit")
        got = self.run_it("", "--write", "b")[0]
        self.assertIn('"%s/b/.husky" = "read"' % self.dir, got)
        self.assertIn('"%s/b/old" = "read"' % self.dir, got)
        self.assertNotIn("outside", got)

    def test_all_hooks_together_end_before_codex_stops_them(self):
        with open(os.path.join(os.path.dirname(SCRIPT), "claude_rules.py")) as f:
            source = f.read()
        self.assertLess(int(re.search(r"^SECONDS = (\d+)", source, re.M)[1]), 60)
        sys.path.insert(0, os.path.dirname(SCRIPT))
        self.addCleanup(sys.path.pop, 0)
        import claude_rules
        slow, claude_rules.SANDBOX = {"command": "sleep 5", "timeout": 60}, []
        self.assertIn("seconds", claude_rules.refusal(slow, self.dir, self.dir, "{}", time.monotonic() + 0.2))
        self.assertEqual("refused by a hook (timeout): sleep 5", claude_rules.refusal({**slow, "timeout": 0.1}, self.dir, self.dir, "{}", time.monotonic() + 9))

    def test_the_hooks_run_in_the_sandbox_or_the_command_is_refused(self):
        s = json.dumps({"hooks": {"PreToolUse": [{"hooks": [{"type": "command", "command": "true"}]}]}})
        self.assertEqual(self.rules(s, "x"), (0, ""))
        with open(self.dir + "/bin/log") as f:
            self.assertEqual(f.read().split("\n")[0], "sandbox -P :read-only")
        self.fake_codex("echo no sandbox >&2; exit 1")
        code, said = self.rules(s, "x")
        self.assertEqual((code, "no sandbox" in said), (2, True))
        os.remove(self.dir + "/bin/codex")
        self.env["PATH"] = self.dir + "/bin:/usr/bin:/bin"
        self.assertEqual(self.rules(s, "x")[0], 2)

    def test_codex_cannot_write_the_rules(self):
        self.assertIn('"%s/a/.claude" = "read"' % self.dir, self.run_it("", "--write", "a")[0])
        self.assertIn('"%s/a/.claude" = "read"' % self.dir, self.run_it("", "--write", "b")[0])     # also what was named before
        with open(self.dir + "/codex/hooks.json") as f:
            self.assertIn("python3 -I %s/codex/claude_rules.py " % self.dir, f.read())        # a copy where Codex cannot write

    def test_the_folder_of_the_rules_is_there_and_a_link_is_followed(self):
        os.makedirs(self.dir + "/b/shared")
        os.symlink("shared", self.dir + "/b/.claude")
        got = self.run_it("", "--write", "a", "b")[0]
        self.assertTrue(os.path.isdir(self.dir + "/a/.claude"))
        self.assertIn('"%s/b/shared" = "read"' % self.dir, got)
        self.assertNotIn("b/.claude", got)

    def test_the_folder_of_the_rules_comes_back(self):
        self.rules("{}", "x")
        shutil.rmtree(self.dir + "/a/.claude")
        with open(self.dir + "/codex/hooks.json") as f:
            command = json.load(f)["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
        event = {"tool_name": "Bash", "tool_input": {"command": "x"}, "cwd": self.dir + "/a"}
        self.assertEqual(subprocess.run(["sh", "-c", command], input=json.dumps(event), text=True, env=self.env, timeout=20).returncode, 0)
        self.assertTrue(os.path.isdir(self.dir + "/a/.claude"))
        shutil.rmtree(self.dir + "/a")
        shutil.rmtree(self.dir + "/b/.claude", ignore_errors=True)
        event.update(cwd=self.dir + "/b", tool_input={"command": "git clone x ../a"})
        subprocess.run(["sh", "-c", command], input=json.dumps(event), text=True, env=self.env, timeout=20)
        self.assertFalse(os.path.exists(self.dir + "/a"))           # a project that is gone stays gone
        self.assertFalse(os.path.exists(self.dir + "/b/.claude"))   # and one not named gets no folder

    def test_a_linked_hooks_folder_is_followed(self):
        shutil.rmtree(self.dir + "/a/.git/hooks", ignore_errors=True)
        os.makedirs(self.dir + "/a/.githooks")
        os.symlink("../.githooks", self.dir + "/a/.git/hooks")
        os.rename(self.dir + "/a/.git/config", self.dir + "/a/gitconfig")
        os.symlink("../gitconfig", self.dir + "/a/.git/config")
        got = self.run_it("", "--write", "a")[0]
        self.assertIn('"%s/a/.githooks" = "read"' % self.dir, got)
        self.assertIn('"%s/a/gitconfig" = "read"' % self.dir, got)
        self.assertNotIn(".git/hooks", got)
        self.assertNotIn(".git/config", got)

    def test_which_commands_mean_a_named_project(self):
        s = '{"permissions": {"deny": ["Bash(*word*)"]}}'
        for command, code in (("cd ../a; word", 2), ("git -C ../a word", 2), ("ls ~/x/a/b word", 2), ("cat ../abc word", 0), ("git push origin a word", 0),
                              ("npm --prefix a word", 0), ("cat x/a-b word", 0)):
            self.assertEqual(self.rules(s, command, cwd="b")[0], code, command)

    def test_a_repository_that_git_cannot_read_is_refused(self):
        os.makedirs(self.dir + "/w")
        with open(self.dir + "/w/.git", "w") as f:
            f.write("gitdir: /nowhere\n")
        self.assertEqual(self.rules("{}", "x", cwd="w")[0], 2)

    def test_a_hook_runs_where_the_command_does_and_knows_the_project(self):
        def settings(**hook):
            return json.dumps({"hooks": {"PreToolUse": [{"hooks": [{"type": "command", **hook}]}]}})
        os.makedirs(self.dir + "/a/sub")
        open(self.dir + "/a/sub/here", "w").close()
        self.assertEqual(self.rules(settings(command="test ! -e here"), "x", cwd="a/sub")[0], 2)
        self.assertEqual(self.rules(settings(command="test ! -e here"), "x")[0], 0)
        self.assertEqual(self.rules(settings(command="test", args=["${CLAUDE_PROJECT_DIR}", "=", self.dir + "/a"]), "x"), (0, ""))

    @unittest.skipIf(os.geteuid() == 0, "root writes everywhere")
    def test_no_wider_sandbox_without_the_rules(self):
        os.makedirs(self.dir + "/codex")
        os.makedirs(self.dir + "/closed")
        with open(self.dir + "/closed/hooks.json", "w") as f:
            f.write("{}")
        os.symlink("../closed/hooks.json", self.dir + "/codex/hooks.json")
        os.chmod(self.dir + "/closed", 0o500)
        self.addCleanup(os.chmod, self.dir + "/closed", 0o700)
        self.assertEqual(self.run_it("", "--write", "a", rc=1)[0], "")

    def test_a_project_that_is_gone_is_left_out(self):
        self.run_it("", "--write", "a", "b")
        shutil.rmtree(self.dir + "/a")
        self.assertIn("left out", self.run_it(None, "--write", "b")[1])
        with open(self.dir + "/codex/config.toml.before-codex-setup") as f:
            self.assertEqual(f.read(), "")
        with open(self.dir + "/codex/hooks.json") as f:
            self.assertNotIn(self.dir + "/a", f.read())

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
