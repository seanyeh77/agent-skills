import os, shutil, stat, subprocess, sys, tempfile, tomllib, unittest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "codex_setup.py")


class Setup(unittest.TestCase):
    def setUp(self):
        self.dir = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.path = self.dir + "/codex/config.toml"
        self.env = {**{k: v for k, v in os.environ.items() if not k.startswith("GIT_")}, "CODEX_HOME": self.dir + "/codex", "XDG_CACHE_HOME": self.dir + "/cache"}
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
        for text in ("", 'model = "x"', 'model = "x"\n\n[tui]\ntheme = "a" # mine\n', '[permissions.dev]\nextends = ":workspace"\n',
                     '[permissions.dev.filesystem]\n"/x" = "read"\n'):
            got, _ = self.run_it(text, "--write", "a")
            new = tomllib.loads(got)
            self.assertEqual((new["project_doc_fallback_filenames"], new["default_permissions"]), (["CLAUDE.md"], "dev"))
            files = new["permissions"]["dev"]["filesystem"]
            self.assertEqual([files[a], files[a + "/hooks"], files[a + "/config"], files[self.dir + "/cache/lanes"]], ["write", "read", "read", "write"])
            self.assertEqual(new["permissions"]["dev"]["extends"], ":workspace")
            self.assertNotIn("network", new["permissions"]["dev"])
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

    def test_names_the_rules_that_do_not_come_along(self):
        os.makedirs(self.dir + "/a/.claude")
        with open(self.dir + "/a/.claude/settings.json", "w") as f:
            f.write('{"permissions": {"deny": ["Bash(rm *)"]}, "hooks": {"PreToolUse": []}}')
        said = self.run_it("", "a")[1]
        self.assertIn("deny Bash(rm *)", said)
        self.assertIn("hook PreToolUse", said)


if __name__ == "__main__":
    unittest.main()
