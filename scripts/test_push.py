#!/usr/bin/env python3
"""push.sh in a small repository: nothing is published that was not in the list shown before."""
import json, os, re, shutil, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
# Stands in for the claude command, so that a test never touches the real installed plugins. installed.json holds
# what is installed; "plugin update" copies the version from served.json (what the marketplace serves after its update).
FAKE = """#!%s
import json, os, sys
d = os.path.dirname(os.path.abspath(__file__))
args = sys.argv[1:]
open(d + "/calls", "a").write(" ".join(args) + "\\n")
have = json.load(open(d + "/installed.json"))
if args[:2] == ["plugin", "list"]:
    print(json.dumps([{"id": k, "version": v} for k, v in have.items()]))
elif args[:2] == ["plugin", "update"]:
    have[args[2]] = json.load(open(d + "/served.json")).get(args[2], have[args[2]])
    json.dump(have, open(d + "/installed.json", "w"))
""" % sys.executable


class Push(unittest.TestCase):
    def setUp(self):
        self.top = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.top, True)
        os.makedirs(self.top + "/bin")
        with open(self.top + "/bin/claude", "w") as f:
            f.write(FAKE)
        os.chmod(self.top + "/bin/claude", 0o755)
        self.installed({}, {})
        self.env = {**ENV, "PATH": self.top + "/bin:" + os.environ["PATH"]}
        os.makedirs(self.top + "/r/scripts")
        shutil.copy(HERE + "/push.sh", self.top + "/r/scripts/push.sh")
        self.checks("exit 0")
        self.sh("git init -q --bare -b main ../up && git init -q -b main && git remote add origin ../up && git add -A"
                " && git commit -qm base && git push -q origin main")
        self.change("old", "a forgotten commit")
        self.change("new", "the release")

    def sh(self, cmd, want=0):
        r = subprocess.run(cmd, shell=True, cwd=self.top + "/r", env=self.env, capture_output=True, text=True)
        self.assertEqual(r.returncode, want, cmd + "\n" + r.stdout + r.stderr)
        return r.stdout + r.stderr

    def checks(self, body):
        with open(self.top + "/r/scripts/check.sh", "w") as f:
            f.write("#!/bin/sh\n%s\n" % body)
        os.chmod(self.top + "/r/scripts/check.sh", 0o755)

    def change(self, plugin, message):
        self.sh("mkdir -p plugins/%s && echo x >> plugins/%s/f && git add -A && git commit -qm '%s'" % (plugin, plugin, message))

    def code(self):
        return re.search(r"scripts/push\.sh ([0-9a-f]{8})$", self.sh("scripts/push.sh", 3), re.M)[1]

    def published(self, branch="main"):
        return self.sh("git -C ../up log --format=%%s %s" % branch).splitlines()

    def test_lists_everything_and_stops(self):
        out = self.sh("scripts/push.sh", 3)
        self.assertRegex(out, r"a forgotten commit +\[old\]")
        self.assertRegex(out, r"the release +\[new\]")
        self.assertEqual(self.published(), ["base"])

    def test_the_code_pushes(self):
        self.sh("scripts/push.sh " + self.code())
        self.assertEqual(self.published(), ["the release", "a forgotten commit", "base"])
        self.assertIn("nothing to push", self.sh("scripts/push.sh"))

    def test_a_changed_list_needs_a_new_code(self):
        code = self.code()
        self.change("late", "came later")
        self.assertIn("show", self.sh("scripts/push.sh " + code, 1))
        self.sh("git reset -q --hard HEAD~1 && git switch -qc other")      # the same commits to another branch
        self.sh("scripts/push.sh " + code, 1)
        self.assertEqual(self.published(), ["base"])

    def test_checks_still_decide(self):
        self.checks("exit 1")
        self.sh("git commit -qam 'broken'")
        self.sh("scripts/push.sh " + self.code(), 1)
        self.assertEqual(self.published(), ["base"])

    def test_a_commit_made_during_the_checks_stays_here(self):
        self.checks("git commit -q --allow-empty -m 'during the checks'")
        self.sh("git commit -qam 'slow checks'")
        self.sh("scripts/push.sh " + self.code())
        self.assertEqual(self.published()[0], "slow checks")

    def installed(self, now, served):
        for name, d in (("installed", now), ("served", served)):
            with open("%s/bin/%s.json" % (self.top, name), "w") as f:
                json.dump(d, f)

    def calls(self):
        with open(self.top + "/bin/calls") as f:
            return f.read()

    def released(self, version):
        """This repository becomes a marketplace whose plugin "new" is at version."""
        os.makedirs(self.top + "/r/.claude-plugin", exist_ok=True)
        os.makedirs(self.top + "/r/plugins/new/.claude-plugin", exist_ok=True)
        with open(self.top + "/r/.claude-plugin/marketplace.json", "w") as f:
            json.dump({"name": "m"}, f)
        with open(self.top + "/r/plugins/new/.claude-plugin/plugin.json", "w") as f:
            json.dump({"name": "new", "version": version}, f)
        self.sh("git add -A && git commit -qm 'release %s'" % version)

    def test_after_a_push_the_installed_copy_is_updated(self):
        self.released("1.1.0")
        self.installed({"new@m": "1.0.0", "other@elsewhere": "9"}, {"new@m": "1.1.0"})
        self.assertIn("/reload-plugins", self.sh("scripts/push.sh " + self.code()))
        calls = self.calls()
        self.assertIn("plugin marketplace update m", calls)
        self.assertIn("plugin update new@m", calls)
        self.assertNotIn("other", calls)

    def test_an_installed_copy_that_stays_old_is_reported(self):
        self.released("1.1.0")
        self.installed({"new@m": "1.0.0"}, {})
        out = self.sh("scripts/push.sh " + self.code(), 4)
        self.assertIn("installed new is 1.0.0, the repository has 1.1.0", out)
        self.assertIn("claude plugin update <plugin>@m", out)
        self.assertEqual(self.published()[0], "release 1.1.0")

    def test_nothing_installed_or_another_branch_changes_nothing(self):
        self.released("1.1.0")
        self.sh("scripts/push.sh " + self.code())
        self.assertNotIn("plugin update", self.calls())
        os.remove(self.top + "/bin/calls")
        self.installed({"new@m": "1.0.0"}, {})
        self.sh("git switch -qc side && git commit -q --allow-empty -m side")
        self.sh("scripts/push.sh " + self.code())
        self.assertFalse(os.path.exists(self.top + "/bin/calls"))

    def test_uncommitted_changes(self):
        self.sh("touch extra")
        self.assertIn("uncommitted", self.sh("scripts/push.sh", 1))

    # a new minor version of lean-dev-flow needs 3 product deliveries on the one before it

    def ldf(self, version, push=False):
        os.makedirs(self.top + "/r/plugins/lean-dev-flow/.claude-plugin", exist_ok=True)
        with open(self.top + "/r/plugins/lean-dev-flow/.claude-plugin/plugin.json", "w") as f:
            json.dump({"name": "lean-dev-flow", "version": version}, f)
        self.sh("git add -A && git commit -qm 'lean-dev-flow %s'" % version + (" && git push -q origin main" if push else ""))

    def delivery_logs(self, *logs):
        """Each log is a list of (類型, 外掛版本) rows, or text as it is; returns the paths of the logs."""
        paths = []
        for i, rows in enumerate(logs):
            path = "%s/log%d.md" % (self.top, i)
            with open(path, "w", encoding="utf-8") as f:
                f.write(rows if isinstance(rows, str) else "# 流程紀錄\n\n| 日期 | 類型 | 外掛版本 | 牆鐘 |\n|---|---|---|---|\n"
                        + "".join("| 2027-01-0%d | %s | %s | 40 |\n" % (n + 1, k, v) for n, (k, v) in enumerate(rows)))
            paths.append(path)
        with open(self.top + "/conf/delivery-logs", "w") as f:
            f.write("".join(p + "\n" for p in paths))
        return paths

    def gate(self):
        os.makedirs(self.top + "/conf")
        self.env["AGENT_SKILLS_DELIVERY_LOGS"] = self.top + "/conf/delivery-logs"
        self.ldf("1.22.0", push=True)
        self.ldf("1.23.0")

    def test_minor_version_without_the_list_stops_and_says_how(self):
        self.gate()
        out = self.sh("scripts/push.sh", 1)
        self.assertIn("cannot be read", out)
        self.assertIn("mkdir -p %s/conf && echo" % self.top, out)
        self.assertIn("--first-baseline", out)
        self.assertEqual(self.published()[0], "lean-dev-flow 1.22.0")

    def test_minor_version_counts_product_rows_since_the_last_minor(self):
        self.gate()
        self.delivery_logs([("產品", "1.22.0"), ("外掛修正", "1.22.1"), ("產品", "1.21.3"), ("試用", "1.22.0")], [("產品", "1.22.1")])
        self.assertIn("2 product deliveries on 1.22 or later", self.sh("scripts/push.sh", 1))
        self.assertIn("2 product deliveries", self.sh("scripts/push.sh 00000000", 1))        # the push step too
        self.delivery_logs([("產品", "1.22.0"), ("外掛修正", "1.22.1"), ("產品", "1.21.3")], [("產品", "1.22.1"), ("產品", "1.22.1")])
        self.sh("scripts/push.sh " + self.code())
        self.assertEqual(self.published()[0], "lean-dev-flow 1.23.0")

    def test_unreadable_or_odd_logs_stop(self):
        self.gate()
        self.delivery_logs([("產品", "1.22.0")] * 3)
        os.remove(self.top + "/log0.md")
        self.assertIn("log0.md (listed in", self.sh("scripts/push.sh", 1))
        self.delivery_logs("| 日期 | 版本 |\n|---|---|\n| 1 | 產品 |\n")
        self.assertIn("no table with the columns 類型 and 外掛版本", self.sh("scripts/push.sh", 1))
        with open(self.top + "/conf/delivery-logs", "w") as f:
            f.write("\n")
        self.assertIn("lists no delivery log", self.sh("scripts/push.sh", 1))
        self.assertEqual(self.published()[0], "lean-dev-flow 1.22.0")

    def test_a_fix_is_not_counted(self):
        self.gate()
        self.sh("git reset -q --hard HEAD~1")
        self.ldf("1.22.1")
        self.sh("scripts/push.sh " + self.code())
        self.assertEqual(self.published()[0], "lean-dev-flow 1.22.1")

    def test_a_plugin_not_published_yet_is_not_counted(self):
        os.makedirs(self.top + "/conf")
        self.env["AGENT_SKILLS_DELIVERY_LOGS"] = self.top + "/conf/delivery-logs"   # no list: would stop a new minor
        self.ldf("1.23.0")
        self.sh("scripts/push.sh " + self.code())
        self.assertEqual(self.published()[0], "lean-dev-flow 1.23.0")

    def test_first_baseline_lets_one_release_through_and_keeps_why(self):
        self.gate()
        self.assertIn("needs a reason", self.sh("scripts/push.sh --first-baseline ''", 1))
        out = self.sh("scripts/push.sh --first-baseline 'the first release after the reset'", 3)
        code = re.search(r"scripts/push\.sh ([0-9a-f]{8})$", out, re.M)[1]
        self.assertFalse(os.path.exists(self.top + "/conf/release-gate.log"))                # kept when it pushes
        self.sh("scripts/push.sh --first-baseline 'the first release after the reset' " + code)
        self.assertEqual(self.published()[0], "lean-dev-flow 1.23.0")
        with open(self.top + "/conf/release-gate.log") as f:
            self.assertRegex(f.read(), r"^\S+Z [0-9a-f]{12} the first release after the reset\n$")
        self.ldf("1.24.0")                                                                     # the second time: refused
        for args in ("", " 00000000"):
            self.assertIn("used once already", self.sh("scripts/push.sh --first-baseline again" + args, 1))
        self.assertEqual(self.published()[0], "lean-dev-flow 1.23.0")

    def test_first_baseline_is_refused_when_the_gate_log_has_a_line(self):
        self.gate()
        with open(self.top + "/conf/release-gate.log", "w") as f:
            f.write("\n")                                                                      # blank: not a use yet
        self.sh("scripts/push.sh --first-baseline first", 3)
        with open(self.top + "/conf/release-gate.log", "a") as f:
            f.write("2026-12-16T00:00:00Z 0123456789ab by hand\n")
        self.assertIn("used once already", self.sh("scripts/push.sh --first-baseline first", 1))
        self.assertEqual(self.published()[0], "lean-dev-flow 1.22.0")


if __name__ == "__main__":
    unittest.main()
