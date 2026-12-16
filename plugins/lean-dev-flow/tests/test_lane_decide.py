#!/usr/bin/env python3
"""python3 test_lane_decide.py: lane.sh decide makes a decision file with every part of a 決定單, and decide --print
prints the 決定單 from the files, or nothing at all when one of them has a part missing or empty."""
import json, os, shutil, subprocess, sys, tempfile, unittest
os.environ["LEAN_DEV_FLOW_LOG"] = "off"   # the hooks run by these tests do not count as real use

HERE = os.path.dirname(os.path.abspath(__file__))
LANE = os.path.join(HERE, "..", "skills", "lean-dev-flow", "scripts", "lane.sh")
ASK = os.path.join(HERE, "..", "hooks", "plain_ask.py")
ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "LEAN_DEV_FLOW_ASK": "", "LEAN_DEV_FLOW_ASK_ALLOW": ""}
PARTS = ("情況", "選項", "建議", "不決定的話", "同意後我會做到")

FILLED = {
    "情況": "3 月用匯率 30 買了 100 美元的股票，現在匯率 32。\n成本會差 200 元。",
    "選項": "- 選項 A：用買進那天的匯率 → 你會看到成本 3,000 元\n選項 B：用今天的匯率 → 你會看到成本 3,200 元，每天會變",
    "建議": "A，因為成本不該每天變。之後要改：要重算",
    "不決定的話": "先照 A 做，畫面上標「暫定」。",
    "同意後我會做到": "實作 → 合併到本機主幹（可退回）；不推送、不部署。",
}


class Decide(unittest.TestCase):
    def setUp(self):
        self.top = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.top, True)
        self.repo = self.top + "/repo"
        os.makedirs(self.repo)
        self.run_("git init -q")

    def run_(self, cmd, want=0):
        r = subprocess.run(cmd, shell=True, cwd=self.repo, capture_output=True, text=True,
                           env={**ENV, "LANE_ROOT": self.top + "/lanes", "LANE": LANE})
        self.assertEqual(r.returncode, want, cmd + "\n" + r.stdout + r.stderr)
        return r

    def new(self, title, parts=None, drop=(), extra=""):
        """A file made by lane.sh decide, its parts filled from parts (a part in drop is taken out with its heading)."""
        path = self.run_('bash "$LANE" decide "%s" --affects src/a.py' % title).stdout.strip()
        with open(path, encoding="utf-8") as f:
            text = f.read()
        for name, body in (parts or {}).items():
            text = text.replace("## %s\n" % name, "## %s\n%s\n" % (name, body), 1)
        for name in drop:
            start = text.index("## %s\n" % name)
            text = text[:start] + text[text.index("\n## ", start + 1) + 1:]
        with open(path, "w", encoding="utf-8") as f:
            f.write(text + extra)
        return path

    def print_(self, *paths, want=0):
        return self.run_('bash "$LANE" decide --print ' + " ".join("'%s'" % p for p in paths), want)

    def ask(self, msg):
        r = subprocess.run([sys.executable, ASK], input=json.dumps({"session_id": "s", "last_assistant_message": msg}),
                           capture_output=True, text=True, env=ENV)
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        return r.stdout

    def test_a_new_file_has_every_part_and_keeps_lines_1_and_2(self):
        path = self.new("美元成本用哪天的匯率")
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
        self.assertEqual(lines[:3], ["待決定", "affects: src/a.py", "# 美元成本用哪天的匯率"])
        for name in PARTS + ("決定理由",):
            self.assertIn("## " + name, lines)
        r = self.print_(path, want=1)                          # the hints do not count as written
        self.assertEqual(r.stdout, "")
        self.assertIn("、".join(PARTS), r.stderr)

    def test_a_filled_file_prints_the_sheet(self):
        path = self.new("美元成本用哪天的匯率", {**FILLED, "決定理由": "使用者選 A"})
        self.assertEqual(self.print_(path).stdout, "\n".join([
            "## 需要你決定：1 件",
            "**1. 美元成本用哪天的匯率**",
            "- 你會遇到的情況：3 月用匯率 30 買了 100 美元的股票，現在匯率 32。",
            "  成本會差 200 元。",
            "- 選項 A：用買進那天的匯率 → 你會看到成本 3,000 元",
            "- 選項 B：用今天的匯率 → 你會看到成本 3,200 元，每天會變",
            "- 我的建議：A，因為成本不該每天變。之後要改：要重算",
            "- 不決定的話：先照 A 做，畫面上標「暫定」。",
            "",
            "同意後我會做到：實作 → 合併到本機主幹（可退回）；不推送、不部署。",
            "全部照建議就回「照建議」。", ""]))

    def test_the_printed_sheet_passes_plain_ask(self):
        one = self.new("美元成本用哪天的匯率", FILLED)
        two = self.new("卡片沒有帳單時", {**FILLED, "同意後我會做到": "只實作，不合併。"})
        for paths in ((one,), (one, two)):
            sheet = self.print_(*paths).stdout
            self.assertEqual(self.ask("## 交付\n完成。\n\n" + sheet), "", sheet)
            # the same sheet without its scope lines is sent back: the check looks at them
            cut = "\n".join(l for l in sheet.splitlines() if not l.startswith("同意"))
            self.assertIn("同意後", self.ask(cut), cut)

    def test_two_files_one_sheet(self):
        one = self.new("一", FILLED)
        two = self.new("二", FILLED)
        out = self.print_(one, two).stdout
        self.assertTrue(out.startswith("## 需要你決定：2 件\n**1. 一**\n"), out)
        self.assertIn("\n**2. 二**\n", out)
        self.assertEqual(out.count("同意後我會做到："), 1)               # the same scope: said once
        three = self.new("三", {**FILLED, "同意後我會做到": "只實作。"})
        out = self.print_(one, three).stdout
        self.assertIn("同意第 1 件後我會做到：實作", out)
        self.assertIn("同意第 2 件後我會做到：只實作。", out)

    def test_a_missing_or_empty_part_prints_nothing(self):
        good = self.new("好", FILLED)
        for name in PARTS:
            empty = self.new("空" + name, {k: v for k, v in FILLED.items() if k != name})
            gone = self.new("缺" + name, FILLED, drop=(name,))
            for path in (empty, gone):
                r = self.print_(good, path, want=1)           # one good file does not make half a sheet
                self.assertEqual(r.stdout, "", path)
                self.assertIn(path + ": 缺少或空白的段落：" + name + "\n", r.stderr)
                self.assertNotIn(good, r.stderr)
        blank = self.new("只有空白", {**FILLED, "建議": "   \n\n<!-- 之後寫 -->"})
        self.assertIn("建議", self.print_(blank, want=1).stderr)

    def test_no_title_two_parts_of_a_name_or_no_file(self):
        notitle = self.new("無標題", FILLED)
        with open(notitle, encoding="utf-8") as f:
            text = f.read().replace("# 無標題\n", "")
        with open(notitle, "w", encoding="utf-8") as f:
            f.write(text)
        self.assertIn("沒有標題", self.print_(notitle, want=1).stderr)
        with open(notitle, "w", encoding="utf-8") as f:              # a # line inside a part is not the title
            f.write(text.replace("## 情況\n", "## 情況\n# 小標\n"))
        self.assertIn("沒有標題", self.print_(notitle, want=1).stderr)
        twice = self.new("兩次", FILLED, extra="\n## 建議\nB\n")
        self.assertIn("「建議」出現兩次", self.print_(twice, want=1).stderr)
        r = self.print_(self.repo + "/no-such.md", want=1)
        self.assertEqual(r.stdout, "")
        self.assertIn("no-such.md: cannot read", r.stderr)
        self.assertEqual(self.run_('bash "$LANE" decide --print', 1).stdout, "")

    def test_a_title_named_like_a_part_is_a_title(self):
        path = self.new("建議", FILLED)
        self.assertIn("**1. 建議**", self.print_(path).stdout)


if __name__ == "__main__":
    unittest.main()
