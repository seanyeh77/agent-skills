#!/usr/bin/env python3
# reads: scripts/push.sh .githooks/pre-push plugins/lean-dev-flow/skills/lean-dev-flow/templates/scripts/push.py
"""push.sh in a small repository: nothing is published that was not in the list shown before."""
import json, os, re, shlex, shutil, subprocess, sys, tempfile, time, unittest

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
        scan = "/plugins/lean-dev-flow/skills/lean-dev-flow/templates/scripts/"
        os.makedirs(self.top + "/r" + scan)
        shutil.copy(HERE + "/.." + scan + "push.py", self.top + "/r" + scan)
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

    def test_a_secret_is_not_pushed_even_when_a_later_commit_removed_it(self):
        secret = "ghp_" + "a1B2" * 9
        self.sh("echo 'token = %s' > plugins/new/t && git add -A && git commit -qm oops && git rm -q plugins/new/t && git commit -qm gone" % secret)
        out = self.sh("scripts/push.sh", 1)
        self.assertIn("looks like a secret, not pushed", out)
        self.assertIn("plugins/new/t", out)
        self.assertNotIn(secret, out)
        self.assertEqual(self.published(), ["base"])

    def test_without_the_scan_nothing_is_pushed(self):
        self.sh("git rm -rq plugins/lean-dev-flow && git commit -qm 'no scan'")
        self.sh("scripts/push.sh", 1)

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

    def test_a_changed_plugin_needs_a_new_version(self):
        self.released("1.0.0")
        self.sh("git push -q origin main")
        self.change("early", "a new plugin")                                   # looked at first; the next one still counts
        self.change("new", "work without a version")
        for args in ("", " 01234567", " --because why"):                       # no code is printed, and none is taken
            self.assertIn("plugins/new/ changed but its version did not", self.sh("scripts/push.sh" + args, 1))
        self.assertEqual(self.published()[0], "release 1.0.0")
        self.sh("""mkdir -p plugins/late/.claude-plugin && echo '{"name": "late", "version": "1.0.0"}' > plugins/late/.claude-plugin/plugin.json""")
        self.released("1.0.1")                                                  # "late" was never published: nothing to compare with
        self.sh("scripts/push.sh " + self.code())
        self.assertEqual(self.published()[:2], ["release 1.0.1", "work without a version"])

    def test_checks_still_decide(self):
        self.checks("exit 1")
        self.sh("git commit -qam 'broken'")
        self.sh("scripts/push.sh " + self.code(), 1)
        self.assertEqual(self.published(), ["base"])

    def test_a_check_that_just_passed_on_these_files_is_not_run_again(self):
        self.checks("echo ran; exit 1")                      # were it run, nothing would be published
        with open(self.top + "/r/dev.json", "w") as f:
            f.write('{"check": "bash scripts/check.sh"}\n')
        self.sh("git add -A && git commit -qm checked")
        lanes, now, tree = self.top + "/lanes", int(time.time()), self.sh("git rev-parse HEAD^{tree}").strip()
        os.mkdir(lanes)
        def log(*lines):
            with open(lanes + "/checked.log", "w") as f:
                f.write("".join("%s %s %d %s lane\n" % x for x in lines))
        good = (tree, "passed", now - 60, "96")
        log(good)
        self.assertIn("ran", self.sh("scripts/push.sh " + self.code(), 1))                      # no lanes in this repository
        with open(self.top + "/r/.git/lean-dev-flow-lanes", "w") as f:
            f.write(lanes + "\n")
        for lines in ([("0" * 40, "passed", now, "96")], [(tree, "passed", now - 3700, "96")], [(tree, "passed", now + 900, "96")],
                      [(tree, "failed", now - 900, "x.log"), good], [good, (tree, "failed", now, "x.log")], []):
            log(*lines)
            self.assertIn("ran", self.sh("scripts/push.sh " + self.code(), 1), lines)
        os.remove(lanes + "/checked.log")
        self.assertIn("ran", self.sh("scripts/push.sh " + self.code(), 1))
        self.assertEqual(self.published(), ["base"])
        log(good)
        self.assertIn("passed on exactly these files 1 min ago", self.sh("scripts/push.sh " + self.code()))
        self.assertEqual(self.published()[0], "checked")
        self.sh("echo '{\"check\": \"true\"}' > dev.json && git commit -qam 'another check'")
        log((self.sh("git rev-parse HEAD^{tree}").strip(), "passed", now, "96"))
        self.assertIn("ran", self.sh("scripts/push.sh " + self.code(), 1))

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
        self.env["XDG_CONFIG_HOME"] = self.top + "/xdg"
        self.assertIn("Reopen each open session", self.sh("scripts/push.sh " + self.code()))
        calls = self.calls()
        self.assertIn("plugin marketplace update m", calls)
        self.assertIn("plugin update new@m", calls)
        self.assertNotIn("other", calls)

    def test_with_the_trigger_of_cck_nothing_is_left_to_do(self):
        self.released("1.1.0")
        self.installed({"new@m": "1.0.0"}, {"new@m": "1.1.0"})
        os.makedirs(self.top + "/xdg/systemd/user")
        with open(self.top + "/xdg/systemd/user/cck-restart.path", "w") as f:
            f.write("# Written by cck trigger install; cck trigger remove deletes it.\n")
        self.env["XDG_CONFIG_HOME"] = self.top + "/xdg"
        out = self.sh("scripts/push.sh " + self.code())
        self.assertIn("Nothing to do", out)
        self.assertNotIn("/reload-plugins", out)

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

    # a new minor version of lean-dev-flow needs a piece of product work done with it, or a reason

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
        self.assertEqual(self.published()[0], "lean-dev-flow 1.22.0")

    def test_minor_version_needs_a_product_row_of_its_own_version(self):
        self.gate()
        self.delivery_logs([("產品", "1.22.0")] * 5 + [("外掛修正", "1.23.0"), ("產品", "1.23.1")], [("產品", "11.23.0")])
        self.assertIn("no 產品 row of its own version", self.sh("scripts/push.sh", 1))
        self.assertIn("--because", self.sh("scripts/push.sh 00000000", 1))                   # the push step too
        self.delivery_logs([("產品", "1.22.0")], [("產品", "1.23.0")])
        self.assertIn("2027-01-01 | 產品 | 1.23.0 | 40", self.sh("scripts/push.sh", 3))         # shown with the list
        self.sh("scripts/push.sh " + self.code())
        self.assertEqual(self.published()[0], "lean-dev-flow 1.23.0")

    def test_unreadable_or_odd_logs_stop(self):
        self.gate()
        self.delivery_logs([("產品", "1.23.0")])
        os.remove(self.top + "/log0.md")
        self.assertIn("log0.md", self.sh("scripts/push.sh", 1))
        self.delivery_logs("| 日期 | 版本 |\n|---|---|\n| 產品 | 1.23.0 |\n")
        self.assertIn("no 產品 row", self.sh("scripts/push.sh", 1))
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

    def test_a_reason_releases_is_shown_and_is_kept(self):
        self.gate()
        self.assertIn("needs a reason", self.sh("scripts/push.sh --because ' '", 1))
        for version, why in (("1.23.0", "two reviews; it's needed now"), ("1.24.0", "again")):      # as often as needed
            if version != "1.23.0":
                self.ldf(version)
            quoted = shlex.quote(why)
            out = self.sh("scripts/push.sh --because " + quoted, 3)
            self.assertIn("because: " + why, out)
            step = re.search(r"Then: (scripts/push.sh.*)$", out, re.M)[1]
            code = step.split()[-1]
            self.sh("scripts/push.sh " + code, 1)                                              # the reason is part of the yes
            self.sh("scripts/push.sh --because 'something else' " + code, 1)
            self.sh(step)                                                                      # as printed
            self.assertEqual(self.published()[0], "lean-dev-flow " + version)
        with open(self.top + "/conf/release-gate.log") as f:
            self.assertRegex(f.read(), r"^\S+Z [0-9a-f]{12} two reviews; it's needed now\n\S+Z [0-9a-f]{12} again\n$")

    def test_a_failed_push_keeps_no_reason(self):
        self.gate()
        self.checks("exit 1")
        self.sh("git commit -qam broken")
        code = re.search(r"([0-9a-f]{8})$", self.sh("scripts/push.sh --because why", 3), re.M)[1]
        self.sh("scripts/push.sh --because why " + code, 1)
        self.assertFalse(os.path.exists(self.top + "/conf/release-gate.log"))

    def test_only_push_sh_pushes_to_main(self):
        shutil.copy(HERE + "/../.githooks/pre-push", self.top + "/r/.git/hooks/pre-push")
        self.assertIn("scripts/push.sh", self.sh("git push -q origin main", 1))
        self.sh("git push -q origin main:side")                                                # other branches: free
        self.assertEqual(self.published(), ["base"])
        self.sh("scripts/push.sh " + self.code())
        self.assertEqual(self.published()[0], "the release")


if __name__ == "__main__":
    unittest.main()
