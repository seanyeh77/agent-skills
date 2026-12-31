#!/usr/bin/env python3
# reads: scripts/retro_facts.py plugins/lean-dev-flow/skills/lean-dev-flow/scripts plugins/lean-dev-flow/hooks plugins/lean-dev-flow/.claude-plugin
"""python3 test_retro_facts.py: the facts file for a review, from a made-up hook log, lanes folder, transcript and dev-flow log."""
import datetime as D, json, os, subprocess, sys, tempfile, time, unittest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "retro_facts.py")
SESSION = "11111111-2222-3333-4444-555555555555"


def git(cwd, *args):
    subprocess.run(["git", "-C", cwd, "-c", "user.name=t", "-c", "user.email=t@t", *args], check=True, capture_output=True)


class Facts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        self.home = os.path.join(self.d, "home")
        self.work = os.path.join(self.d, "work")     # not a git repository: no lanes, no dev-flow-log
        os.makedirs(self.home)
        os.makedirs(self.work)
        self.log = os.path.join(self.d, "hooks.log")

    def tearDown(self):
        self.tmp.cleanup()

    def run_it(self, *args, cwd=None):
        out = os.path.join(self.d, "out", "facts.md")
        env = dict(os.environ, HOME=self.home, LEAN_DEV_FLOW_LOG=self.log)
        env.pop("CLAUDE_CONFIG_DIR", None)
        r = subprocess.run([sys.executable, SCRIPT, "--out", out, *args], cwd=cwd or self.work, env=env,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(out, encoding="utf-8") as f:
            return f.read()

    def section(self, text, n):
        start = text.index("## %d." % n)
        end = text.find("\n## ", start + 1)
        return text[start:end if end > 0 else None]

    def transcript(self, events, sub=()):
        path = os.path.join(self.d, SESSION + ".jsonl")
        with open(path, "w") as f:
            f.write("".join(json.dumps(e) + "\n" for e in events))
        if sub:
            os.makedirs(os.path.join(self.d, SESSION, "subagents"))
            with open(os.path.join(self.d, SESSION, "subagents", "agent-a1.jsonl"), "w") as f:
                f.write("".join(json.dumps(e) + "\n" for e in sub))
        return path

    def test_nothing_to_read_still_writes_every_section_with_a_reason(self):
        text = self.run_it()
        for n in (1, 2, 3, 4):
            self.assertIn("沒有資料：", self.section(text, n), "section %d:\n%s" % (n, text))
        self.assertIn("no hook log at " + self.log, text)
        self.assertIn("no lanes folder", text)
        self.assertIn("not in a git repository", text)
        self.assertIn("## 5. 協調者觀察", text)

    def test_hook_log_turned_off_says_so(self):
        out = os.path.join(self.d, "facts.md")
        env = dict(os.environ, HOME=self.home, LEAN_DEV_FLOW_LOG="off")
        subprocess.run([sys.executable, SCRIPT, "--out", out], cwd=self.work, env=env, check=True, capture_output=True)
        with open(out, encoding="utf-8") as f:
            self.assertIn("沒有資料：LEAN_DEV_FLOW_LOG turns the hook log off", f.read())

    def test_hook_counts_keep_to_the_session_and_the_time(self):
        with open(self.log, "w") as f:
            f.write("2026-01-02T00:00:00Z dispatch_guard deny %s\n" % SESSION   # exactly at --since: counted
                    + "2026-01-02T00:06:00Z dispatch_guard deny %s\n" % SESSION
                    + "2026-01-02T00:07:00Z plain_ask block %s\n" % SESSION
                    + "2026-01-02T00:08:00Z handback_guard deny other-session\n"     # another conversation
                    + "2026-01-01T23:00:00Z wait_guard deny %s\n" % SESSION   # before --since
                    + "not a line\n")
        path = self.transcript([{"timestamp": "2026-01-02T00:00:00Z", "type": "user", "message": {"content": "go"}}])
        hooks = self.section(self.run_it("--transcript", path, "--since", "2026-01-02T00:00:00+00:00"), 2)
        self.assertIn("| dispatch_guard | 2 | 0 | 0 |", hooks)
        self.assertIn("| plain_ask | 0 | 1 | 0 |", hooks)
        self.assertNotIn("handback_guard", hooks)
        self.assertNotIn("wait_guard", hooks)
        self.assertIn("1 lines of the log were not readable", hooks)
        self.assertIn("沒有被擋的呼叫", hooks)

    def test_refused_calls_show_the_first_200_characters_also_of_agents(self):
        command = "echo " + "x" * 195 + "TAIL-AFTER-200"
        events = [
            {"timestamp": "2026-01-02T00:01:00Z", "type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": command}}]}},
            {"timestamp": "2026-01-02T00:01:01Z", "type": "user", "message": {"content": [
                {"type": "tool_result", "tool_use_id": "t1", "is_error": True,
                 "content": "PreToolUse:Bash hook error: 手動合併改用 lane.sh merge"}]}},
            {"timestamp": "2026-01-02T00:02:00Z", "type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": "t2", "name": "Bash", "input": {"command": "ls"}}]}},
            {"timestamp": "2026-01-02T00:02:01Z", "type": "user", "message": {"content": [   # a failure, not a hook
                {"type": "tool_result", "tool_use_id": "t2", "is_error": True, "content": "Exit code 1"}]}},
            {"timestamp": "2026-01-02T00:03:00Z", "type": "attachment", "attachment": {
                "type": "hook_blocking_error", "hookName": "Stop", "blockingError": {"blockingError": "這則訊息要使用者做決定"}}},
        ]
        sub = [
            {"timestamp": "2026-01-02T00:04:00Z", "type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": "s1", "name": "SubagentHandback", "input": {"message": "結果：完成\n第二行"}}]}},
            {"timestamp": "2026-01-02T00:04:01Z", "type": "user", "message": {"content": [
                {"type": "tool_result", "tool_use_id": "s1", "is_error": True,
                 "content": [{"type": "text", "text": "PreToolUse:SubagentHandback hook error: 交回 9 行"}]}]}},
        ]
        hooks = self.section(self.run_it("--transcript", self.transcript(events, sub)), 2)
        self.assertIn("PreToolUse Bash：" + command[:200] + " ←「手動合併改用 lane.sh merge」", hooks)
        self.assertNotIn("TAIL-AFTER-200", hooks)
        self.assertIn("TAIL-AFTER-200", command)   # so the line above can fail
        self.assertIn("PreToolUse SubagentHandback：結果：完成 第二行 ←「交回 9 行」", hooks)
        self.assertIn("Stop：(退回的是回答本身，紀錄裡沒有) ←「這則訊息要使用者做決定」", hooks)
        self.assertNotIn("Exit code 1", hooks)
        self.assertEqual(hooks.count("\n- "), 3, hooks)

    def refusal(self, minute, n):
        return [{"timestamp": "2026-01-02T00:%02d:00Z" % minute, "type": "assistant", "message": {"content": [
                    {"type": "tool_use", "id": "u%d" % n, "name": "Bash", "input": {"command": "call-%d" % n}}]}},
                {"timestamp": "2026-01-02T00:%02d:01Z" % minute, "type": "user", "message": {"content": [
                    {"type": "tool_result", "tool_use_id": "u%d" % n, "is_error": True,
                     "content": "PreToolUse:Bash hook error: no"}]}}]

    def test_refusals_before_since_are_left_out(self):
        events = self.refusal(1, 1) + self.refusal(5, 2) + [
            {"timestamp": "2026-01-02T00:02:00Z", "type": "attachment", "attachment": {
                "type": "hook_blocking_error", "hookName": "Stop", "blockingError": {"blockingError": "early stop"}}}]
        hooks = self.section(self.run_it("--transcript", self.transcript(events), "--since", "2026-01-02T00:03:00+00:00"), 2)
        self.assertIn("call-2 ", hooks)
        self.assertNotIn("call-1 ", hooks)
        self.assertNotIn("early stop", hooks)

    def test_at_most_60_refusals_listed_and_the_rest_counted(self):
        for n, more in ((60, None), (61, "- 另有 1 次沒列出")):
            events = [e for i in range(n) for e in self.refusal(i % 60, i)]
            hooks = self.section(self.run_it("--transcript", self.transcript(events)), 2)
            os.unlink(os.path.join(self.d, SESSION + ".jsonl"))
            self.assertEqual(hooks.count("：call-"), 60, n)
            if more:
                self.assertIn(more, hooks)
            else:
                self.assertNotIn("另有", hooks)

    def make_lanes(self):
        repo = os.path.join(self.d, "repo")
        os.makedirs(repo)
        git(repo, "init", "-q", "-b", "main")
        git(repo, "commit", "-q", "--allow-empty", "-m", "base")
        base = subprocess.run(["git", "-C", repo, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        root = os.path.join(self.d, "lanes")
        lane = os.path.join(root, "a1")
        os.makedirs(lane)
        git(repo, "worktree", "add", "-q", "-b", "lane-a1", os.path.join(lane, "tree"), base)
        tree = os.path.join(lane, "tree")
        for i in range(3):
            with open(os.path.join(tree, "hot.py"), "w") as f:
                f.write(str(i))
            with open(os.path.join(tree, "cold%d.py" % (i % 2)), "w") as f:
                f.write(str(i))
            git(tree, "add", "-A")
            git(tree, "commit", "-q", "-m", "c%d" % i)
        with open(os.path.join(lane, "base"), "w") as f:
            f.write(base + "\n")
        with open(os.path.join(lane, "report.md"), "w") as f:
            f.write("".join("報告第 %d 行\n" % i for i in range(1, 11)))
        with open(os.path.join(lane, "review-abcdef123456.md"), "w") as f:
            f.write("擋合併 0\n應修 1\n小問題 2\n細節不列\n")
        os.makedirs(os.path.join(root, "a2"))                      # a lane whose worktree was removed
        with open(os.path.join(root, "a2", "base"), "w") as f:
            f.write(base + "\n")
        open(os.path.join(root, "a2", "report.md"), "w").close()
        os.makedirs(os.path.join(root, "retro"))                   # not a lane: no base file
        with open(os.path.join(root, "unreviewed.log"), "w") as f:
            f.write("2026-01-01T00:00:00Z old 1234 into main without review: before\n"
                    "2026-01-02T00:10:00Z a1 abcd into main without review: docs only\n")
        return repo, root

    def test_lanes_report_review_unreviewed_and_files_of_three_commits(self):
        repo, root = self.make_lanes()
        lanes = self.section(self.run_it("--lanes", root, "--since", "2026-01-02T00:00:00+00:00"), 3)
        self.assertIn("報告第 8 行", lanes)
        self.assertNotIn("報告第 9 行", lanes)
        self.assertIn("review-abcdef123456.md：擋合併 0 / 應修 1 / 小問題 2", lanes)
        self.assertNotIn("細節不列", lanes)
        self.assertIn("3 次以上 commit 的檔：hot.py（3）", lanes)
        self.assertNotIn("cold0.py（", lanes)                     # changed by two commits
        self.assertIn("### a2", lanes)
        self.assertIn("report.md is empty", lanes)
        self.assertIn("the worktree is removed", lanes)
        self.assertNotIn("### retro", lanes)
        self.assertIn("a1 abcd into main without review: docs only", lanes)
        self.assertNotIn("old 1234", lanes)

    def test_lanes_folder_is_found_from_the_repository_or_the_out_folder(self):
        repo, root = self.make_lanes()
        with open(os.path.join(repo, ".git", "lean-dev-flow-lanes"), "w") as f:
            f.write(root + "\n")
        self.assertIn("lanes 資料夾：" + root, self.run_it(cwd=repo))
        out = os.path.join(root, "retro", "facts.md")
        env = dict(os.environ, HOME=self.home, LEAN_DEV_FLOW_LOG=self.log)
        subprocess.run([sys.executable, SCRIPT, "--out", out], cwd=self.work, env=env, check=True, capture_output=True)
        with open(out, encoding="utf-8") as f:
            self.assertIn("lanes 資料夾：" + root, f.read())

    def age(self, path, seconds):
        """sets the time of path and every file in it (not below) to seconds ago"""
        t = time.time() - seconds
        for f in [path] + ([os.path.join(path, n) for n in os.listdir(path)] if os.path.isdir(path) else []):
            os.utime(f, (t, t))

    def test_only_lanes_that_moved_since_are_listed_also_removed_ones(self):
        repo, root = self.make_lanes()
        for name, report in (("gone-20260101-120000", "舊的歸檔"), ("done-20261216-101010", "新的歸檔"), ("odd", "名稱不合")):
            os.makedirs(os.path.join(root, "archive", name))
            with open(os.path.join(root, "archive", name, "report.md"), "w") as f:
                f.write(report + "\n")
            with open(os.path.join(root, "archive", name, "review-0123456789ab.md"), "w") as f:
                f.write("擋合併 0\n應修 0\n小問題 %d\n" % len(name))
        self.age(os.path.join(root, "archive", "gone-20260101-120000"), 7200)
        self.age(os.path.join(root, "a2"), 7200)                       # no worktree: only its files count
        self.age(os.path.join(root, "a1"), 7200)                       # its files are old, its commits are not
        since = "@%d" % (time.time() - 3600)
        lanes = self.section(self.run_it("--lanes", root, "--since", since), 3)
        self.assertIn("### done（已刪除，歸檔於 archive/done-20261216-101010）", lanes)
        self.assertIn("新的歸檔", lanes)
        self.assertIn("review-0123456789ab.md：擋合併 0 / 應修 0 / 小問題 20", lanes)
        self.assertIn("### odd（已刪除，歸檔於 archive/odd）", lanes)
        self.assertIn("### a1\n", lanes)
        self.assertIn("舊的歸檔", self.section(self.run_it("--lanes", root), 3))   # so the line below can fail
        self.assertNotIn("舊的歸檔", lanes)
        self.assertNotIn("### gone", lanes)
        self.assertNotIn("### a2", lanes)
        self.assertIn("另有 2 個 lane 在 --since 之前就沒有動靜，沒列出。", lanes)
        self.assertEqual(lanes.count("\n### "), 3, lanes)
        later = self.section(self.run_it("--lanes", root, "--since", "@%d" % (time.time() + 60)), 3)
        self.assertIn("no lane in %s moved since --since" % root, later)
        self.assertIn("另有 5 個 lane", later)
        self.assertNotIn("\n### ", later)

    def test_what_counts_as_moving(self):
        repo, root = self.make_lanes()
        T = int(time.time()) - 3600
        git(repo, "worktree", "add", "-q", "-b", "lane-a3", os.path.join(root, "a3", "tree"), "main")   # no commit of its own
        with open(os.path.join(root, "a3", "base"), "w") as f:
            f.write(subprocess.run(["git", "-C", repo, "rev-parse", "HEAD"], capture_output=True, text=True).stdout)
        for lane, t in (("a1", None), ("a2", T), ("a3", T - 10)):          # a2: a file exactly at --since
            if t:
                for n in os.listdir(os.path.join(root, lane)):
                    os.utime(os.path.join(root, lane, n), (t, t))
        os.makedirs(os.path.join(root, "archive", "r-20260101-000000"))
        for n, t in (("report.md", T - 10), ("review-0123456789ab.md", T + 10)):   # only the review is new
            with open(os.path.join(root, "archive", "r-20260101-000000", n), "w") as f:
                f.write("%s 的內容\n" % n)
            os.utime(os.path.join(root, "archive", "r-20260101-000000", n), (t, t))
        other = os.path.join(self.d, "other")                                  # nothing but a line of unreviewed.log
        os.makedirs(other)
        with open(os.path.join(other, "unreviewed.log"), "w") as f:
            f.write(D.datetime.fromtimestamp(T, D.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") + " z 1234 into main without review: 剛好\n")
        lanes = self.section(self.run_it("--lanes", root, other, "--since", "@%d" % T), 3)
        self.assertIn("### a2\n", lanes)
        self.assertIn("### r（已刪除", lanes)
        self.assertNotIn("### a3", lanes)                       # its base commit is new, the lane did nothing
        self.assertIn("另有 1 個 lane 在 --since 之前", lanes)
        self.assertIn("lanes 資料夾：" + other, lanes)
        self.assertIn("without review: 剛好", lanes)
        self.assertNotIn("其他", lanes)

    def test_other_lanes_folders_are_listed_only_when_something_moved(self):
        repo, root = self.make_lanes()
        others = []
        for name, ago in (("quiet", 7200), ("busy", 0)):
            d = os.path.join(self.d, "all", name)
            os.makedirs(os.path.join(d, "x"))
            with open(os.path.join(d, "x", "base"), "w") as f:
                f.write("0\n")
            with open(os.path.join(d, "x", "report.md"), "w") as f:
                f.write("%s 的報告\n" % name)
            self.age(os.path.join(d, "x"), ago)
            others.append(d)
        empty = os.path.join(self.d, "all", "empty")          # not a lanes folder at all
        os.makedirs(empty)
        since = "@%d" % (time.time() - 3600)
        for args in (["--lanes", root, *others, empty], ["--lanes", root, "--lanes", others[0], "--lanes", others[1], empty]):
            lanes = self.section(self.run_it(*args, "--since", since), 3)
            self.assertIn("lanes 資料夾：" + root, lanes)
            self.assertIn("lanes 資料夾：" + others[1], lanes)
            self.assertIn("busy 的報告", lanes)
            self.assertNotIn(others[0], lanes)
            self.assertNotIn(empty, lanes)
            self.assertIn("其他 2 個 lanes 資料夾在 --since 之後沒有動靜，沒列出。", lanes)
        everything = self.section(self.run_it("--lanes", root, *others), 3)
        self.assertIn("quiet 的報告", everything)                # so the assertion on others[0] above can fail
        if os.geteuid() != 0:                                     # root reads it anyway
            os.chmod(others[0], 0)
            try:
                locked = self.section(self.run_it("--lanes", root, others[0], others[1]), 3)
            finally:
                os.chmod(others[0], 0o755)
            self.assertIn("lanes 資料夾：%s\n\n沒有資料：not readable" % others[0], locked)
            self.assertIn("busy 的報告", locked)                  # the others are still there
            self.assertIn("lanes 資料夾：" + root, locked)
        missing = self.section(self.run_it("--lanes", os.path.join(self.d, "nosuch"), others[1]), 3)
        self.assertIn("does not exist", missing)                 # the first is always shown, with why
        self.assertIn("busy 的報告", missing)

    def test_since_in_seconds_is_the_same_time(self):
        with open(self.log, "w") as f:
            f.write("2026-01-02T00:00:00Z dispatch_guard deny x\n2026-01-01T23:59:59Z plain_ask deny x\n")
        text = self.run_it("--since", "@1767312000")                # 2026-01-02T00:00:00Z
        self.assertIn("| dispatch_guard | 1 | 0 | 0 |", text)
        self.assertNotIn("plain_ask", text)
        for bad in ("@", "@x", "@1e400", "@nan"):
            r = subprocess.run([sys.executable, SCRIPT, "--out", os.path.join(self.d, "f.md"), "--since", bad],
                               cwd=self.work, capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0, bad)
            self.assertIn("--since " + bad, r.stderr)
            self.assertFalse(os.path.exists(os.path.join(self.d, "f.md")), bad)

    def test_suggestions_adopted_but_not_done(self):
        repo = os.path.join(self.d, "proj")
        os.makedirs(os.path.join(repo, "docs"))
        git(repo, "init", "-q", "-b", "main")
        with open(os.path.join(repo, "docs", "dev-flow-log.md"), "w") as f:
            f.write("# 開發紀錄\n\n| 日期 | 功能 | 時間 |\n|---|---|---|\n| 01-01 | 採用這個字在別的表 | 10 |\n\n"
                    "## 2026-01-01 功能甲\n\n| # | 建議 | 狀態 |\n|---|---|---|\n"
                    "| 1 | 決定一件一檔 | 採用 |\n| 2 | 刪掉行數上限 | 不採用 |\n| 3 | 合併口檢查 | 已落實於 1.21.0 |\n"
                    "| 4 | 環境在開 lane 時備好 | 採用（下一版） |\n")
        git(repo, "add", "-A")
        part = self.section(self.run_it(cwd=repo), 4)
        self.assertIn("- 決定一件一檔（2026-01-01 功能甲）", part)
        self.assertIn("- 環境在開 lane 時備好（2026-01-01 功能甲）", part)
        for gone in ("刪掉行數上限", "合併口檢查", "採用這個字在別的表"):
            self.assertNotIn(gone, part)

    def test_dev_flow_log_without_the_table_says_so(self):
        log = os.path.join(self.d, "dev-flow-log.md")
        with open(log, "w") as f:
            f.write("| 日期 | 功能 |\n|---|---|\n| 01-01 | 甲 |\n\n| 項目 | 狀態 |\n|---|---|\n| 舊的 | 採用 |\n")
        self.assertIn("has no table with the columns 建議 and 狀態", self.section(self.run_it("--log", log), 4))
        self.assertIn("not readable", self.section(self.run_it("--log", log + ".missing"), 4))

    def test_session_stats_figures_come_from_session_stats(self):
        path = self.transcript([
            {"timestamp": "2026-01-02T00:00:00Z", "type": "user", "message": {"id": "1", "content": "go"}},
            {"timestamp": "2026-01-02T00:03:00Z", "type": "assistant", "message": {"id": "2", "content": [{"type": "text", "text": "ok"}]}}])
        stats = self.section(self.run_it("--transcript", path), 1)
        self.assertIn("total 3:00 = model 3:00", stats)
        self.assertNotIn("沒有資料", stats)

    def test_two_runs_at_once_leave_one_whole_file_and_no_temp_file(self):
        out = os.path.join(self.d, "out", "facts.md")
        os.makedirs(os.path.dirname(out))
        env = dict(os.environ, HOME=self.home, LEAN_DEV_FLOW_LOG=self.log)
        runs = [subprocess.Popen([sys.executable, SCRIPT, "--out", out], cwd=self.work, env=env,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.PIPE) for _ in range(2)]
        self.assertEqual([r.wait() for r in runs], [0, 0], [r.stderr.read() for r in runs])
        for r in runs:
            r.stderr.close()
        with open(out, encoding="utf-8") as f:
            text = f.read()
        self.assertEqual(text.count("# 回顧的事實"), 1, text)
        self.assertTrue(text.endswith("最多 15 行：派回顧代理前寫好 -->\n"), text[-200:])
        self.assertEqual(os.listdir(os.path.dirname(out)), ["facts.md"])

    def test_a_failed_write_leaves_no_temp_file(self):
        out = os.path.join(self.d, "out", "facts.md")
        os.makedirs(os.path.join(out, "x"))   # a folder where the file should go: the last step fails
        env = dict(os.environ, HOME=self.home, LEAN_DEV_FLOW_LOG=self.log)
        r = subprocess.run([sys.executable, SCRIPT, "--out", out], cwd=self.work, env=env, capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(os.listdir(os.path.dirname(out)), ["facts.md"])

    def test_bad_since_is_refused(self):
        r = subprocess.run([sys.executable, SCRIPT, "--out", os.path.join(self.d, "f.md"), "--since", "yesterday"],
                           cwd=self.work, capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("--since yesterday", r.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.d, "f.md")))


if __name__ == "__main__":
    unittest.main()
