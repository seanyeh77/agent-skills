#!/usr/bin/env python3
# reads: skills/slidev-decks/scripts skills/slidev-decks/templates skills/slidev-decks/references skills/motion-canvas/scripts
"""python3 test_new_deck.py: what new_deck.py creates, and the columns --check reads beside check_slides.py's."""
import contextlib, importlib.util, io, json, os, re, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

sys.dont_write_bytecode = True
SCRIPT = Path(__file__).resolve().parent.parent / "skills" / "slidev-decks" / "scripts" / "new_deck.py"
spec = importlib.util.spec_from_file_location("new_deck", SCRIPT)
nd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nd)


class Scaffold(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp()).resolve() / "slides"
        self.addCleanup(shutil.rmtree, self.root.parent, True)

    def run_it(self, name):
        r = subprocess.run([sys.executable, str(SCRIPT), str(self.root), name, "--title", "Demo"], capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr

    def files(self):
        return {p.relative_to(self.root).as_posix(): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

    def test_every_import_resolves(self):
        self.assertEqual(self.run_it("demo")[0], 0)
        files = self.files()
        for f in nd.TEMPLATES.rglob("*.*"):
            self.assertTrue([k for k in files if k.endswith("/" + f.name) or k == f.name], f.name)
        for name, text in files.items():
            for target in re.findall(r"""(?:from|@import|import)\s+['"](\.[^'"]+)['"]""", text.decode()):
                at = (self.root / name).parent / target
                self.assertTrue(at.is_file() or at.with_suffix(".ts").is_file(), f"{name}: {target}")
        used = set(re.findall(r"<([A-Z]\w+)[\s/]", "".join(t.decode() for n, t in files.items() if n.endswith((".md", ".vue")))))
        own = {Path(n).stem for n in files if n.startswith("components/")}
        self.assertEqual(used - own - {"Transition", "Teleport", "CodeBlockWrapper"}, set())
        self.assertTrue(files["styles/index.css"].startswith(b"@import './motion.css';"))

    def test_a_new_deck_has_the_whole_look(self):
        out = self.run_it("demo")[1]
        files = self.files()
        self.assertIn(b"@import './theme.css';", files["styles/index.css"])
        self.assertLessEqual({"layouts/cover.vue", "layouts/textbook.vue", "slide-top.vue", "utils/split.js"}, set(files))
        self.assertNotIn("佈景規則", out)
        self.assertNotIn("找不到 layouts", out)

    def test_a_deck_with_its_own_stylesheet_keeps_its_look(self):
        for index in ("index.css", "index.ts"):
            with self.subTest(index):
                shutil.rmtree(self.root, True)
                (self.root / "styles").mkdir(parents=True)
                (self.root / "styles" / index).write_text("")
                out = self.run_it("demo")[1]
                self.assertIn("佈景規則", out)
                self.assertIn("找不到 layouts/cover.vue", out)
                self.assertFalse({"styles/theme.css", "layouts/section.vue", "slide-top.vue"} & set(self.files()))

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_the_index_holds_words_only(self):
        self.run_it("demo")
        script = (self.root / "scripts" / "slide-index.mjs").read_text(encoding="utf-8")
        start, end = script.index("function dataWords"), script.index("function strings")
        code = script[start:end].replace("export ", "") + "\nconsole.log(JSON.stringify(process.argv.slice(1).map(plainText)))"
        cases = {
            """<Camera :views="[{ src: 'a/plan-2.webp', alt: 'Floor plan', r: [10, 20, 300, 40] }]" />""": "Floor plan",
            '<p class="src-cap big">Source: 3 runs, note: kept</p>': "Source: 3 runs, note: kept",
            '<img src="/dark.png" alt="Dark mode">': "Dark mode",
        }
        r = subprocess.run(["node", "--input-type=module", "-e", code, *cases], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        got = [re.sub(r"(?: ,)+ ?| ,", " ", t).strip(" ,/") for t in json.loads(r.stdout)]
        self.assertEqual(got, list(cases.values()))

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_json_is_coloured_and_unchanged(self):
        name = r'"b\"c"'
        src = '{"a": [1.5, -2, true, null], ' + name + ': "x < y: 3"}'
        js = f"import {{ hlJson }} from {json.dumps((nd.TEMPLATES / 'utils' / 'hl.js').as_uri())}; console.log(hlJson({json.dumps(src)})[0])"
        html = subprocess.run(["node", "--input-type=module", "-e", js], capture_output=True, text=True, check=True).stdout.strip()
        self.assertEqual(re.findall(r't-jkey">(.*?)<', html), ['"a"', name])
        self.assertEqual(re.findall(r't-jnum">(.*?)<', html), ["1.5", "-2", "true", "null"])
        self.assertEqual(re.findall(r't-jstr">(.*?)<', html), ['"x &lt; y: 3"'])
        self.assertEqual(re.sub(r"<[^>]*>", "", html).replace("&lt;", "<"), src)

    def test_one_copy_button_for_all(self):
        self.assertNotIn("utils/copy.js'", self.run_it("demo")[1])
        self.assertIn(b"import '../utils/copy.js'", self.files()["setup/main.ts"])
        for f in nd.TEMPLATES.rglob("*.*"):
            if f.name != "copy.js":
                self.assertNotRegex(f.read_text(), r"navigator\.clipboard|execCommand", f.name)
        shutil.rmtree(self.root)
        (self.root / "setup").mkdir(parents=True)
        (self.root / "setup" / "main.ts").write_text("export default 1")
        self.assertIn("import '../utils/copy.js'", self.run_it("demo")[1])

    def test_search_is_wired_or_named(self):
        self.assertNotIn("搜尋投影片", self.run_it("demo")[1])
        own = {"vite.config.ts": "export default {}", "setup/shortcuts.ts": "export default 1", "custom-nav-controls.vue": "<template />"}
        for present in (["vite.config.ts"], ["setup/shortcuts.ts"], ["custom-nav-controls.vue"], list(own)):
            with self.subTest(present):
                shutil.rmtree(self.root)
                (self.root / "setup").mkdir(parents=True)
                for name in present:
                    (self.root / name).write_text(own[name])
                out, files = self.run_it("demo")[1], self.files()
                self.assertIn("搜尋投影片的接線不完整", out)
                self.assertIn("wiring.md", out)
                for name in present:
                    self.assertEqual(files[name].decode(), own[name])
                # the dialog without the plugin breaks the build
                if "slide-index" not in files["vite.config.ts"].decode():
                    self.assertNotIn(b"SlideSearch", files["custom-nav-controls.vue"])

    def test_nothing_is_overwritten(self):
        self.run_it("demo")
        (self.root / "components" / "Dg.vue").write_text("mine")
        (self.root / "styles" / "index.css").write_text(".sd-foot{} .rt th{}")
        (self.root / "utils" / "hl.js").unlink()
        before = self.files()
        for name, code in (("demo", 1), ("other", 0)):
            with self.subTest(name):
                got, out = self.run_it(name)
                self.assertEqual(got, code)
                after = self.files()
                self.assertEqual({k: after[k] for k in before}, before)
                self.assertIn("沒有修改：components/Dg.vue。", out)
                self.assertIn("@import './motion.css';", out)
                self.assertNotIn("佈景規則", out)
        self.assertIn("utils/hl.js", self.files())


class Site(unittest.TestCase):
    def setUp(self):
        self.top = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.top, True)
        self.root = self.top / "slides"
        subprocess.run(["git", "init", "-q", str(self.top)], check=True)
        for name in ("one", "two"):
            self.run_it(str(self.root), name, "--title", f"Deck {name}")

    def run_it(self, *args):
        r = subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_files(self):
        out = self.run_it("--site", str(self.root), "--title", "A & B")
        self.assertEqual([(d["title"], d["path"]) for d in json.loads((self.root / "site/slides.json").read_text())],
                         [("Deck one", "one/"), ("Deck two", "two/")])
        page = (self.root / "site/index.html").read_text()
        self.assertIn("<h1>A &amp; B</h1>", page)
        self.assertIn("<!-- decks -->", page)
        flow = (self.top / ".github/workflows/pages.yml").read_text()
        self.assertIn("path: slides/dist", flow)
        self.assertNotRegex(flow, "SLIDES_DIR|MOTION_DIR")
        self.assertFalse((self.root / "scripts/check-motion.sh").exists())
        for word in (".gitignore", "package-lock.json"):
            self.assertIn(word, out)
        self.assertIn("node scripts/downloads.mjs", flow)
        for name in ("check_slides.py", "check_facts.py", "finish_deck.py"):
            self.assertEqual((self.root / "scripts" / name).read_bytes(), (SCRIPT.parent / name).read_bytes())

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_downloads_on_the_landing_page(self):
        """With a stand-in for finish_deck.py: deck two offers nothing, deck one has a file whose name needs escapes."""
        self.run_it("--site", str(self.root))
        decks = json.loads((self.root / "site/slides.json").read_text())
        decks[0]["downloads"], decks[1]["downloads"] = ["pdf"], []
        (self.root / "site/slides.json").write_text(json.dumps(decks))
        (self.root / "dist").mkdir()
        page = '<head></head><a class="deck" href="one/">One</a><a class="deck" href="two/">Two</a>'
        (self.root / "dist/index.html").write_text(page)
        (self.root / "scripts/finish_deck.py").write_text(
            "import json, sys, pathlib\nassert sys.argv[-2:] == ['--export', 'pdf'], sys.argv\nd = pathlib.Path(sys.argv[3]); d.mkdir(parents=True)\n"
            "(d / 'index.json').write_text(json.dumps([{'file': 'a b.pdf', 'label': 'P<', 'size': 2100000}]))\n")
        for _ in range(2):      # a second run does not add the links again
            r = subprocess.run(["node", "scripts/downloads.mjs"], cwd=self.root, env={**os.environ, "PY": sys.executable}, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        made = (self.root / "dist/index.html").read_text()
        self.assertEqual((made.count("<details"), made.count("<style")), (1, 1))
        self.assertIn('One</a><details class="files">', made)
        self.assertIn('<a href="one/downloads/a%20b.pdf" download>P&lt;</a> <span>2.1 MB</span>', made)
        self.assertTrue(made.endswith('</details><a class="deck" href="two/">Two</a>'))

    def test_motion_and_a_second_run(self):
        self.run_it("--site", str(self.root))
        (self.top / "motion").mkdir()
        (self.top / "motion/package.json").write_text("{}")
        (self.root / "scripts/check-all.sh").write_text("mine")
        out = self.run_it("--site", str(self.root))
        self.assertTrue((self.root / "scripts/check-motion.sh").is_file())
        self.assertTrue((self.root / "scripts/check_motion.py").is_file())
        self.assertEqual((self.root / "scripts/check-all.sh").read_text(), "mine")
        self.assertIn("沒有修改：check-all.sh。", out)

    def test_a_new_deck_is_missing_in_the_list(self):
        self.run_it("--site", str(self.root))
        self.assertIn('"path": "three/"', self.run_it(str(self.root), "three"))

    def test_slides_at_the_top_of_the_repo(self):
        self.run_it(str(self.top), "solo")
        self.run_it("--site", str(self.top))
        self.assertIn("path: dist", (self.top / ".github/workflows/pages.yml").read_text())


class Change(unittest.TestCase):
    HEAD = nd.outline_md("T", "t").split("| 2 |")[0].replace("|  |  |  |  |", "| A | 1 | do x | y |")

    def check(self, change, kind="figure", process=("ls", "2026-12-14", "name to inode"), anim="animated", steps=1, title="Flow", facts=True):
        row = f"| 2 | {title} |  |  | {anim} | {change} | {steps} |  | {kind} |  | " + " | ".join(process) + " |\n"
        if facts is True:
            facts = {"slides": [{"n": 2, "title": title, "items": [{"say": "s", "kind": "step", "must": True, "any": ["inode"]}]}]}
        return self.run_check(self.HEAD + row, facts)

    def run_check(self, text, facts=None):
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()) as out:
            p = Path(d) / "OUTLINE-t.md"
            p.write_text(text, encoding="utf-8")
            if facts is not None:
                (Path(d) / "FACTS-t.json").write_text(json.dumps(facts), encoding="utf-8")
            return nd.check_outline(p), out.getvalue()

    def test_words(self):
        for change in ("出現", "標示、移動", "move", "出現／數值"):
            self.assertEqual(self.check(change)[0], 0, change)
        self.assertIn("animated 沒有寫變化", self.check("")[1])
        self.assertIn("變化「飛入」不在六個詞之內", self.check("出現、飛入")[1])
        self.assertEqual(self.check("", anim="static: 一句話", steps=0, process=("", "", ""))[0], 0)

    def test_tasks(self):
        static = dict(anim="static: 一句話", steps=0, process=("", "", ""))
        self.assertEqual(self.check("", **static)[0], 0)
        row = "| 2 | Flow |  |  | static: 一句話 |  | 0 |  | table |  |  |  |  |\n"
        for task in ("|  |  |  |  |", "| A | 1 |  | y |", "| A | 1 | do x |  |", "| A | 1 | do x |"):
            code, out = self.run_check(self.HEAD.replace("| A | 1 | do x | y |", task) + row)
            self.assertEqual(code, 1, task)
            self.assertIn("沒有寫聽眾看完能做到什麼", out)
        # an OUTLINE written before the table existed
        before, after = self.HEAD.split("## 主題與任務")
        self.assertEqual(self.run_check(before + after.split("## 投影片")[1] + row)[0], 0)

    def test_report_columns(self):
        head = nd.outline_md("T", "t", report=True).split("| 2 |")[0].replace("|  |  |  |  |\n", "| A | 1 | do x | y |\n", 1)
        row = "| 2 | Flow |  |  | static: 一句話 |  | 0 |  | table | %s |  |  |  | %s |\n"
        for source, cells, want in (("a.csv", "關閉共享記憶體 | 預設 | 推論：沒有量", None), ("a.csv", "無 | 預設 | 無", None), ("舉例", " |  | ", None),
                                    ("", " |  | ", None), ("a.csv", " | 預設 | 無", "沒有寫「和預設不同的條件」"),
                                    ("a.csv", "無 |  | ", "「和什麼比」「原因"), ("a.csv", "無 | 預設 | 因為慢", "其中之一開頭")):
            with self.subTest(source + cells):
                code, out = self.run_check(head + row % (source, cells))
                self.assertEqual(code, 1 if want else 0, out)
                self.assertIn(want or "research-report.md", out)
        self.assertNotIn("和什麼比", nd.outline_md("T", "t"))

    def test_process_columns(self):
        for change in nd.MOVING:
            code, out = self.check(change, process=("ls", "", ""))
            self.assertEqual(code, 1)
            self.assertIn("過程頁沒有寫「哪次執行」「什麼變成什麼」", out)
        self.assertEqual(self.check("移動", kind="table", process=("", "", ""))[0], 0)
        self.assertEqual(self.check("標示", process=("", "", ""))[0], 0)
        self.assertIn("process-slide.md", self.check("移動")[1])

    def test_process_slide_needs_the_ledger(self):
        item = {"say": "permission", "kind": "check", "must": True, "any": ["權限"]}
        good = {"slides": [{"n": 2, "title": "open() 的流程", "items": [item]}]}
        for facts, want in ((None, "FACTS-t.json"), (good, None), ({"slides": []}, "2 open() 的流程"),
                            ({"slides": [{**good["slides"][0], "title": "Other"}]}, "Other"),
                            ({"slides": [{**good["slides"][0], "items": [{**item, "must": False}]}]}, "reason")):
            with self.subTest(facts):
                code, out = self.check("標示", title="open() 的流程", facts=facts)
                self.assertEqual(code, 1 if want else 0, out)
                self.assertIn(want or "0 個問題", out)
                self.assertIn("process-slide.md", out)
        self.assertEqual(self.check("移動", process=("不是過程", "a.csv", "1 to 2"), facts=None)[0], 0)
        self.assertEqual(self.check("標示", facts=None)[0], 0)

    def test_the_author_does_not_fill_in_the_checks(self):
        self.assertNotIn("過程：檢查與失敗", nd.outline_md("T", "t"))

    def test_older_table_without_the_column(self):
        self.assertEqual(self.run_check("| # | 標題 | animated | 步數 | 版型 |\n|---|---|---|---|---|\n| 1 | Flow | animated | 1 | figure |\n")[0], 0)


if __name__ == "__main__":
    unittest.main()
