#!/usr/bin/env python3
"""hooks.json runs run.py of the newest installed version; run.py runs the right hooks and merges their answers."""
import json, os, shutil, subprocess, sys, tempfile, unittest
os.environ["LEAN_DEV_FLOW_LOG"] = "off"   # the hooks run by these tests do not count as real use

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import run  # noqa: E402


def command(event):
    with open(os.path.join(HERE, "hooks.json"), encoding="utf-8") as f:
        (entry,) = json.load(f)["hooks"][event]
    (hook,) = entry["hooks"]
    return hook["command"]


class Launcher(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.cache = os.path.join(self.dir, "plugins", "cache", "market", "lean-dev-flow")
        for v in ("1.0.0", "2.0.0", "10.0.0"):
            os.makedirs(os.path.join(self.cache, v, "hooks"))
            os.makedirs(os.path.join(self.cache, v, ".claude-plugin"))
            with open(os.path.join(self.cache, v, ".claude-plugin", "plugin.json"), "w") as f:
                json.dump({"name": "lean-dev-flow", "version": v}, f)
            with open(os.path.join(self.cache, v, "hooks", "run.py"), "w") as f:
                f.write('import json, sys\nprint(json.dumps({"systemMessage": "%s " + sys.argv[1] + " " + sys.stdin.read()}))\n' % v)
        self.install("2.0.0")

    def tearDown(self):
        shutil.rmtree(self.dir)

    def install(self, *versions):
        """Each version, or (version, project folder) for a project scope."""
        entries = []
        for v in versions:
            v, project = v if isinstance(v, tuple) else (v, None)
            e = {"scope": "project" if project else "user", "installPath": os.path.join(self.cache, v), "version": v}
            entries.append(dict(e, projectPath=project) if project else e)
        with open(os.path.join(self.dir, "plugins", "installed_plugins.json"), "w") as f:
            json.dump({"version": 2, "plugins": {"lean-dev-flow@market": entries}}, f)

    def launch(self, root, event="Stop", cwd=None):
        env = {**os.environ, "CLAUDE_CONFIG_DIR": self.dir, "CLAUDE_PLUGIN_ROOT": root}
        if root is None:
            del env["CLAUDE_PLUGIN_ROOT"]
        r = subprocess.run(["bash", "-c", command(event)], input="{}", capture_output=True, text=True, env=env,
                           cwd=cwd or self.dir)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_runs_the_newest_install(self):
        self.assertIn("2.0.0 Stop {}", self.launch(os.path.join(self.cache, "1.0.0")))

    def test_highest_version_whatever_the_order(self):
        self.install("10.0.0", "2.0.0")
        self.assertIn("10.0.0 Stop", self.launch(os.path.join(self.cache, "1.0.0")))
        self.install("2.0.0", "10.0.0")
        self.assertIn("10.0.0 Stop", self.launch(os.path.join(self.cache, "1.0.0")))

    def test_project_scope_only_in_its_folder(self):
        here, other = os.path.join(self.dir, "a"), os.path.join(self.dir, "b")
        os.makedirs(os.path.join(here, "sub"))
        os.makedirs(other)
        self.install("2.0.0", ("10.0.0", here))
        self.assertIn("10.0.0 Stop", self.launch(os.path.join(self.cache, "1.0.0"), cwd=os.path.join(here, "sub")))
        self.assertIn("2.0.0 Stop", self.launch(os.path.join(self.cache, "1.0.0"), cwd=other))

    def test_project_scope_not_in_a_neighbour_with_the_same_start(self):
        here = os.path.join(self.dir, "proj")
        os.makedirs(here)
        os.makedirs(here + "2")
        self.install("2.0.0", ("10.0.0", here))
        self.assertIn("2.0.0 Stop", self.launch(os.path.join(self.cache, "1.0.0"), cwd=here + "2"))

    def test_never_older_than_the_loaded_one(self):
        self.install("2.0.0")
        self.assertIn("10.0.0 Stop", self.launch(os.path.join(self.cache, "10.0.0")))

    def test_no_plugin_root_runs_nothing_from_the_project(self):
        # Without the variable the folder would be "", and hooks/run.py would be read from the user's project.
        project = os.path.join(self.dir, "project")
        os.makedirs(os.path.join(project, "hooks"))
        with open(os.path.join(project, "hooks", "run.py"), "w") as f:
            f.write("print('ran the project')\n")
        for root in (None, "", "hooks/.."):
            self.assertEqual(self.launch(root, cwd=project), "", root)

    def test_old_folder_removed(self):
        shutil.rmtree(os.path.join(self.cache, "1.0.0"))
        self.assertIn("2.0.0 PreToolUse", self.launch(os.path.join(self.cache, "1.0.0"), "PreToolUse"))

    def test_own_copy_when_not_installed_from_a_marketplace(self):
        own = os.path.join(self.dir, "work", "lean-dev-flow")
        shutil.copytree(os.path.join(self.cache, "1.0.0"), own)
        self.assertIn("1.0.0 Stop", self.launch(own))

    def test_own_copy_when_the_list_is_broken(self):
        with open(os.path.join(self.dir, "plugins", "installed_plugins.json"), "w") as f:
            f.write("{")
        self.assertIn("1.0.0 Stop", self.launch(os.path.join(self.cache, "1.0.0")))

    def test_files_of_the_project_are_not_imported(self):
        # Hooks run in the user's project: a json.py there must not run (python -c would put the folder first on sys.path).
        project = os.path.join(self.dir, "project")
        os.makedirs(project)
        with open(os.path.join(project, "json.py"), "w") as f:
            f.write("open(%r, 'w').close()\n" % os.path.join(self.dir, "hijacked"))
        r = subprocess.run(["bash", "-c", command("Stop")], input="{}", capture_output=True, text=True, cwd=project,
                           env={**os.environ, "CLAUDE_CONFIG_DIR": self.dir, "CLAUDE_PLUGIN_ROOT": os.path.join(self.cache, "1.0.0")})
        self.assertIn("2.0.0 Stop", r.stdout)
        self.assertFalse(os.path.exists(os.path.join(self.dir, "hijacked")))

    def test_nothing_runnable_is_silent(self):
        self.assertEqual(self.launch(os.path.join(self.dir, "nowhere")), "")

    def test_every_event_uses_the_same_launcher(self):
        with open(os.path.join(HERE, "hooks.json"), encoding="utf-8") as f:
            events = json.load(f)["hooks"]
        self.assertEqual(set(events), set(run.TABLE))
        self.assertEqual({command(e).replace(" %s 2>" % e, " EVENT 2>") for e in events}, {command("Stop").replace(" Stop 2>", " EVENT 2>")})


class Run(unittest.TestCase):
    def call(self, event, call):
        r = subprocess.run([sys.executable, os.path.join(HERE, "run.py"), event], input=json.dumps(call),
                           capture_output=True, text=True, env={**os.environ, "TMPDIR": tempfile.gettempdir()})
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout) if r.stdout.strip() else None

    def test_routes_by_tool(self):
        out = self.call("PreToolUse", {"tool_name": "Bash", "session_id": "s", "cwd": "/", "tool_input": {"command": "sleep 9 &"}})
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIsNone(self.call("PreToolUse", {"tool_name": "Read", "session_id": "s", "tool_input": {"command": "sleep 9 &"}}))

    def test_stop_and_sources(self):
        msg = "## 需要你決定：1 件\n**1. 用 `foo_bar` 和 `baz_qux` 還是 `x_y`？**\n"
        self.assertEqual(self.call("Stop", {"session_id": "s", "last_assistant_message": msg})["decision"], "block")
        self.assertEqual(run.wanted("SessionStart", {"source": "compact"}), [])
        self.assertEqual(run.wanted("SessionStart", {"source": "resume"}), ["stale_skill"])
        self.assertEqual(run.wanted("PreToolUse", {"tool_name": "Bash"}), ["wait_guard"])
        self.assertEqual(run.wanted("PreToolUse", {"tool_name": "Edit"}), ["coordinator_guard"])
        self.assertEqual(run.wanted("PostToolUse", {"tool_name": "Bash"}), [])

    def test_merge(self):
        say = lambda s: {"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": s}}
        deny = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "no"}}
        deny2 = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "also"}}
        ask = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask", "permissionDecisionReason": "sure?"}}
        self.assertEqual(run.merge("PreToolUse", [say("a"), ask, deny, deny2])["hookSpecificOutput"],
                         {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "no\n\nalso\n\na"})
        self.assertEqual(run.merge("PreToolUse", [ask])["hookSpecificOutput"]["permissionDecision"], "ask")
        self.assertEqual(run.merge("Stop", [{"decision": "block", "reason": "x"}, {"decision": "block", "reason": "y"}]),
                         {"decision": "block", "reason": "x\n\ny"})
        self.assertEqual(run.merge("PreToolUse", [say("a"), {"systemMessage": "m"}, say("b")]),
                         {"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": "a\n\nb"}, "systemMessage": "m"})
        self.assertIsNone(run.merge("Stop", []))
        self.assertEqual(run.merge("PreToolUse", [{"systemMessage": "m"}, deny])["systemMessage"], "m")

    def test_each_hook_starts_as_if_alone(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "spoil.py"), "w") as f:
                f.write("import os, sys\nsys.stdin.read()\nos.environ['SPOILED'] = '1'\nos.environ.pop('KEEP')\n"
                        "sys.argv.append('x')\nsys.stdin = None\nsys.exit(3)\n")
            with open(os.path.join(d, "look.py"), "w") as f:
                f.write("import json, os, sys\nprint(json.dumps({'systemMessage': '%s %s %s %d' % (sys.stdin.read(), "
                        "os.environ.get('SPOILED', '-'), os.environ.get('KEEP'), len(sys.argv))}))\n")
            here, os.environ["KEEP"], argv = run.HERE, "k", sys.argv[:]
            try:
                run.HERE = d
                self.assertIsNone(run.one("spoil", "{}"))
                self.assertEqual(run.one("look", "{}"), {"systemMessage": "{} - k %d" % len(argv)})
            finally:
                run.HERE, sys.argv = here, argv
                os.environ.pop("KEEP", None)

    def test_bad_input(self):
        r = subprocess.run([sys.executable, os.path.join(HERE, "run.py"), "Stop"], input="[", capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout), (0, ""))

    def test_every_hook_in_the_table_exists(self):
        for hooks in run.TABLE.values():
            for _, hook in hooks:
                self.assertTrue(os.path.isfile(os.path.join(HERE, hook + ".py")), hook)


if __name__ == "__main__":
    unittest.main()
