#!/usr/bin/env python3
"""python3 test_check_slides.py: check_slides.py and new_deck.py --check on small made-up slides.

Starts itself again through uv when Playwright is missing, and uses the newest Chromium in Playwright's
cache, or the one named in CHROME. Without uv or Chromium it fails; a skipped check must not look like a pass.
"""
import contextlib, functools, glob, http.server, importlib.util, io, json, os, shutil, subprocess, sys, tempfile, threading, unittest
from pathlib import Path

PLAYWRIGHT = "playwright==1.66.0"
if importlib.util.find_spec("playwright") is None:
    if os.environ.get("CHECK_SLIDES_REEXEC") or not shutil.which("uv"):
        sys.exit("Playwright is missing and uv cannot supply it")
    os.environ["CHECK_SLIDES_REEXEC"] = "1"
    os.execvp("uv", ["uv", "run", "-q", "--no-project", "--with", PLAYWRIGHT, "python", *sys.argv])

from playwright.sync_api import sync_playwright  # noqa: E402

sys.dont_write_bytecode = True
SCRIPTS = Path(__file__).resolve().parent.parent / "skills" / "slidev-decks" / "scripts"
CACHE = Path(os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or Path.home() / ".cache" / "ms-playwright")
CHROME = os.environ.get("CHROME") or max(glob.glob(str(CACHE / "chromium_headless_shell-*/*/*headless*shell")), default=None)


def load(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


cs, nd = load("check_slides"), load("new_deck")
SLIDE = '<div class="slidev-page-1" style="position:absolute;left:0;top:0;width:1920px;height:1080px">%s</div>'


class Browser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.addClassCleanup(cls.pw.stop)
        cls.browser = cls.pw.chromium.launch(executable_path=CHROME)
        cls.addClassCleanup(cls.browser.close)
        cls.page = cls.browser.new_page(viewport={"width": 1920, "height": 1080})

    def kinds(self, body, variant="teaching"):
        self.page.set_content('<body style="margin:0">' + SLIDE % body)
        return [r[0] for r in self.page.evaluate(cs.CHECK_JS, [1, variant])]

    def theme(self, body, hue=175):
        self.page.set_content('<body style="margin:0">' + SLIDE % body)
        return [r[0] for r in self.page.evaluate(cs.THEME_JS, [1, [hue], 4])]

    def test_text_of_any_color_is_checked(self):
        for c in ("#171512", "#000", "#f00", "#808000", "rgb(255,136,0)", "rgba(0,0,0,.5)", "oklch(0.5 0.1 200)",
                  "color-mix(in srgb, #027874 50%, transparent)"):
            with self.subTest(c):
                self.assertIn("small", self.kinds(f'<p style="color:{c};font-size:12px">text</p>'))
                self.assertEqual(self.kinds(f'<p style="color:{c};font-size:40px;opacity:.5">text</p>'), ["dim"])

    def test_transparent_text_is_left_out(self):
        for c in ("transparent", "rgba(255,0,0,0)", "color-mix(in srgb, #f00 0%, transparent)", "oklch(0.5 0.1 200 / 0)"):
            with self.subTest(c):
                self.assertEqual(self.kinds(f'<p style="color:{c};font-size:12px">text</p>'), [])

    def table(self, bg):
        return self.kinds(f'<table style="font-size:30px"><tr><th style="background:{bg}">Head</th></tr><tr><td>Cell</td></tr></table>')

    def test_colored_table_header(self):
        for c in ("#027874", "rgba(2,120,116,0.5)", "color-mix(in srgb, #027874 50%, transparent)", "oklch(0.5 0.1 200)"):
            with self.subTest(c):
                self.assertIn("table", self.table(c))
        for c in ("#eeecea", "transparent", "color(srgb 0.933 0.925 0.918)", "rgba(2,120,116,0)", "rgba(2,120,116,0.1)"):
            with self.subTest(c):
                self.assertEqual(self.table(c), [])

    def test_statement_background(self):
        def body(bg):
            return f'<div class="slidev-layout statement"><div class="st-body" style="background:{bg};font-size:40px">One</div></div>'
        self.assertEqual(self.kinds(body("#eee")), ["statement"])
        self.assertEqual(self.kinds(body("color-mix(in srgb, red 0%, transparent)")), [])

    def test_each_edge_of_the_slide(self):
        for pos in ("top:-60px;left:100px", "top:1060px;left:100px", "top:100px;left:-60px", "top:100px;left:1880px"):
            with self.subTest(pos):
                self.assertEqual(self.kinds(f'<div style="position:absolute;{pos};width:80px;height:80px"></div>'), ["outside"])
        self.assertEqual(self.kinds('<div style="position:absolute;top:0;left:0;width:1920px;height:1080px"></div>'), [])

    def test_symbols(self):
        big = "font-size:40px"
        self.assertEqual(self.kinds(f'<p style="{big}">done ✔</p>'), ["symbol"])
        self.assertEqual(self.kinds(f'<svg width="1800" height="800"><text y="50" style="{big}">a → b</text></svg>'), ["symbol"])
        self.assertEqual(self.kinds(f'<p style="{big};display:none">✔</p>'), [])
        for cls in ("term-body", "slidev-code", "shiki-magic-move-container"):
            with self.subTest(cls):
                self.assertEqual(self.kinds(f'<div class="{cls}" style="font-size:{29 if cls == "term-body" else 31}px">✔ Container web Started</div>'), [])

    def each(self, kind, bad=(), good=(), variant="teaching"):
        for body in bad:
            with self.subTest("bad", body=body):
                self.assertEqual(self.kinds(body, variant), [kind])
        for body in good:
            with self.subTest("good", body=body):
                self.assertEqual(self.kinds(body, variant), [])

    def test_contrast(self):
        p = '<p style="font-size:40px;color:%s;background:%s">text</p>'
        self.each("contrast", bad=[p % ("#aca49a", "#fff"), p % ("#fff", "transparent"), p % ("rgba(0,0,0,.4)", "#fff"),
                                   p % ("#777", "none"), p % ("#171512", "#027874"),
                                   p % ("rgba(255,255,255,.4)", "#171512"),
                                   '<div style="background:#171512"><div style="background:rgba(255,255,255,.05)">' + p % ("#555", "none") + "</div></div>"],
                  good=[p % ("#6d645a", "#fcfbfb"), p % ("#fff", "#027874"), p % ("#767676", "#fff"),
                        '<div style="background:#171512">' + p % ("#eee", "none") + "</div>",
                        '<div style="background:linear-gradient(90deg,#eee 0 50%,#ddd 50% 100%)">' + p % ("#171512", "#fff") + "</div>",
                        '<div style="position:relative;height:30px;background:#e7e7e7"><span style="position:absolute;top:60px;font-size:40px;color:#66707c">50 %</span></div>',
                        '<div class="slidev-code" style="font-size:31px;color:#d73a49;background:#e3f2ef">return</div>',
                        '<pre class="term-body" style="font-size:29px;color:#aaa">$ ls</pre>'])

    def test_background_before_its_text(self):
        hid = "color:transparent"
        cell = '<table style="font-size:40px"><tr><td style="%s">' + '%s</td></tr></table>'
        grid = '<div style="display:grid;font-size:40px"><div style="background:#f6f5f4;border:1px solid #ddd;%s">run %s</div></div>'
        chip = '<code style="background:%s;%s">ls</code>'
        self.each("early-bg", bad=[cell % (hid, chip % ("#eee", "")), grid % (hid, chip % ("#eee", "")),
                                   '<p style="font-size:40px"><mark style="display:inline-block;background:#ff0;color:#0000">key</mark></p>',
                                   '<p style="font-size:40px"><span style="background:linear-gradient(90deg,#eee 0 50%,#ddd 50% 100%);color:#0000">key</span></p>'],
                  good=[cell % (hid, chip % ("transparent", "")), cell % (hid + ";background:#f6f5f4", "text"), grid % (hid, "text"),
                        cell % ("", chip % ("#eee", "opacity:0")), cell % ("", chip % ("#eee", "visibility:hidden")),
                        cell % ("", chip % ("#eee", ""))])
        self.assertNotIn("early-bg", cs.WARNINGS)

    def test_contrast_over_an_image_is_a_warning(self):
        self.each("contrast-bg", bad=['<div style="background:linear-gradient(90deg,#eee 0 50%,#ddd 50% 100%)"><p style="font-size:40px">text</p></div>'])
        self.assertIn("contrast-bg", cs.WARNINGS)
        self.assertNotIn("contrast", cs.WARNINGS)

    BOX = '<div style="width:200px;height:200px;margin:50px;%s"></div>'
    SHADOWS = ("box-shadow:0 2px 8px #0003", "box-shadow:0 0 0 2px #fff, 0 4px 12px rgba(0,0,0,.2)", "filter:drop-shadow(0 0 4px #000)")
    CORNERS = ("border-radius:6px;background:#eee", "border-radius:0 0 8px 0;border:1px solid #000", "border-radius:50%;background:#027874")
    FADING = ("background:linear-gradient(#fff,#eee)", "background:radial-gradient(red 0%, color-mix(in srgb, red 50%, blue) 60%)",
              "background:linear-gradient(90deg, #fff 0 40%, #eee 60% 100%)")

    def test_decoration(self):
        self.each("decor", bad=[self.BOX % x for x in self.SHADOWS + self.CORNERS + self.FADING]
                  + ['<p style="font-size:40px;text-shadow:0 0 4px #999">text</p>',
                     '<p style="font-size:40px"><code style="border-radius:8px;background:#eee">ls</code> <code style="border-radius:8px;background:#eee">cd</code></p>',
                     '<p style="font-size:40px"><span style="border-radius:4px;background:#eee">label</span></p>'],
                  good=[self.BOX % x for x in ("box-shadow:-32px 0 #e3f2ef, 32px 0 #e3f2ef", "box-shadow:0 0 0 2px #fff, 0 0 0 4px #027874",
                                               "border-radius:8px", "border-radius:8px;border:1px solid transparent",
                                               "background:linear-gradient(135deg, #adf0c7 0 8px, #e7e7e7 8px 16px)")]
                  + ['<p style="font-size:40px">run <code style="border-radius:4px;background:#eee">docker ps</code></p>',
                     '<i style="display:block;width:22px;height:22px;border-radius:50%;background:#e2dfdc"></i>'])

    def test_decoration_in_the_ui_variant(self):
        self.each("decor", bad=[self.BOX % x for x in self.FADING], good=[self.BOX % x for x in self.SHADOWS + self.CORNERS], variant="ui")

    def test_emoji(self):
        p = '<p style="font-size:40px">%s</p>'
        self.each("emoji", bad=[p % "go 🚀", p % "careful ⚠️", p % "⭐", '<svg width="1800" height="800"><text y="50">🔥</text></svg>'],
                  good=[p % "# 1 * 2 © ™ ® ↔ ▶", '<pre class="term-body" style="font-size:29px">🚀 started</pre>'])

    def test_title(self):
        def slide(layout, text, style=""):
            return f'<div class="slidev-layout {layout}"><h1 style="font-size:54px;margin:80px;{style}">{text}</h1></div>'
        mid = "text-align:center"
        self.each("title", bad=[slide("textbook", "Why containers?"), slide("textbook", "為什麼需要容器？"), slide("tb-cover", "什麼是容器？"),
                                slide("textbook", "Containers", mid)],
                  good=[slide("textbook", "為什麼需要容器"), slide("textbook", "Containers"), slide("tb-section", "Containers", mid),
                        slide("tb-cover", "Containers", mid), slide("end", "Containers", mid), slide("textbook", "長" * 32),
                        '<p style="font-size:40px">Which one is right?</p>'])

    def test_wording(self):
        p = '<p style="font-size:40px">%s</p>'
        self.each("wording", bad=[p % "同左", p % "兩者相同。", p % "<b>兩者相同</b>"], good=[p % "不同左右", p % "兩者相同的部分合併計算", p % "同一組", p % "重點整理"])
        self.each("reference", bad=[p % "把上例的數字代入", p % "見前面的表"], good=[p % "以上例子都適用"])
        self.assertIn("reference", cs.WARNINGS)

    def test_theme_pass_reads_every_color_form(self):
        for c in ("#0f766e", "color-mix(in srgb, #0f766e 80%, black)", "color-mix(in srgb, #0f766e 40%, transparent)",
                  "oklch(from #0f766e l c h)"):
            with self.subTest(c):
                self.assertEqual(self.theme(f'<p style="color:{c}">text</p>'), ["theme"])
                self.assertEqual(self.theme(f'<svg><rect width="9" height="9" style="fill:{c}"/></svg>'), ["theme"])
        for c in ("#c53228", "#171512", "color-mix(in srgb, #0f766e 10%, transparent)"):
            with self.subTest(c):
                self.assertEqual(self.theme(f'<p style="color:{c}">text</p>'), [])
        # "none" is no color, also right after a real one
        self.assertEqual(self.theme('<svg><rect width="9" height="9" style="fill:#0f766e"/><rect width="9" height="9" style="fill:none"/></svg>'), ["theme"])


TABLE = "| # | title | animated | clicks |\n|---|---|---|---|\n| 1 | Cover | static: cover | 0 |\n| 2 | Flow | animated | 2 |\n"


class Files(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)

    def both(self, text, clicks):
        """Problems according to check_slides.py, and exit code of new_deck.py --check."""
        p = self.dir / "OUTLINE.md"
        p.write_text(text, encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return [k[2] for k in cs.outline_problems(str(p), clicks)], nd.check_outline(p)

    def test_outline(self):
        self.assertEqual(self.both(TABLE, {1: 0, 2: 2}), ([], 0))
        self.assertEqual(self.both(TABLE, {1: 0, 2: 1})[0], ["steps"])
        self.assertEqual(self.both(TABLE, {1: 0, 2: 2, 3: 0})[0], ["slide count", "missing row"])

    def test_a_later_table_is_not_slides(self):
        glossary = "\n## Terms\n\n| term | meaning |\n|---|---|\n| node | a machine |\n| job | a task |\n"
        self.assertEqual(self.both(TABLE + glossary, {1: 0, 2: 2}), ([], 0))

    def test_static_needs_a_real_reason(self):
        for cell in ("static", "static:", "static: 理由", "static：<reason>"):
            with self.subTest(cell):
                self.assertEqual(self.both(TABLE.replace("static: cover", cell), {1: 0, 2: 2}), (["static without reason"], 1))
        self.assertEqual(self.both(TABLE.replace("static: cover", "static：封面"), {1: 0, 2: 2}), ([], 0))

    def test_a_question_is_no_title(self):
        self.assertEqual(self.both(TABLE.replace("Flow", "怎麼運作？"), {1: 0, 2: 2}), ([], 1))

    def test_next_steps(self):
        self.assertEqual(len(cs.next_steps(3, 1, False, None)), 1)
        for warnings in (0, 2):
            for theme in (False, True):
                with self.subTest(warnings=warnings, theme=theme):
                    lines = cs.next_steps(0, warnings, theme, "shots")
                    self.assertLessEqual(len(lines), 5)
                    self.assertEqual(any("--theme" in x for x in lines), not theme)
                    self.assertEqual(any("warning" in x for x in lines), bool(warnings))

    def test_outline_check_names_the_references(self):
        head = "| # | 標題 | animated | 步數 | 資料來源 |\n|---|---|---|---|---|\n"
        for row, names in (("| 1 | 結果 | animated | 1 | results/a.csv |", ["data-animation.md"]),
                           ("| 1 | 在終端機啟動 | animated | 1 | 示意 |", ["command-page.md"]),
                           ("| 1 | 結果 | static: 一個數字 | 0 | results/a.csv |", []),
                           ("| 1 | 流程 | animated | 1 | 示意 |", [])):
            with self.subTest(row):
                p = self.dir / "OUTLINE.md"
                p.write_text(head + row + "\n", encoding="utf-8")
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    self.assertEqual(nd.check_outline(p), 0)
                self.assertEqual([n for n in ("data-animation.md", "command-page.md") if n in out.getvalue()], names)
                self.assertTrue(out.getvalue().endswith("0 個問題\n"))

    def test_named_references_exist(self):
        for variant in ("teaching", "ui"):
            path = cs.reference_line(variant).split(": ")[0].removeprefix("read ")
            self.assertTrue(Path(path).exists(), path)
        for name in ("data-animation.md", "command-page.md", "publish.md", "wiring.md"):
            self.assertTrue((nd.REFERENCES / name).exists(), name)

    def test_new_outline_names_no_local_path(self):
        self.assertNotIn(str(Path.home()), nd.outline_md("T", "t"))
        self.assertNotIn(str(SCRIPTS), nd.outline_md("T", "t"))

    def test_exit_codes_on_a_whole_deck(self):
        """A page that moves like Slidev: slide 1, then slide 2 with two clicks."""
        page = """<meta charset=utf-8><body style="margin:0;font-size:40px"><script>
          const states = ['1', '2', '2?clicks=1', '2?clicks=2']; let i = 0
          const show = () => { document.body.innerHTML = [1, 2].map(n => `<div class="slidev-page-${n}" style="width:1920px;height:1080px;position:absolute;${+states[i][0] === n ? '' : 'display:none'}"><p>slide ${n}</p>%s</div>`).join('') }
          show(); addEventListener('keydown', () => { if (i < 3) { i++; location.hash = '#/' + states[i]; show() } })
        </script>"""
        (self.dir / "good").mkdir(); (self.dir / "bad").mkdir()
        (self.dir / "good" / "index.html").write_text(page % "", encoding="utf-8")
        (self.dir / "bad" / "index.html").write_text(page % '<p style="color:#000;font-size:12px">tiny</p>', encoding="utf-8")
        (self.dir / "OUTLINE.md").write_text(TABLE, encoding="utf-8")

        class Quiet(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *a):
                pass
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(self.dir)))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)

        def run(deck, *extra):
            cmd = [sys.executable, "-B", str(SCRIPTS / "check_slides.py"), f"http://127.0.0.1:{srv.server_port}/{deck}/",
                   "--settle", "50", "--outline", str(self.dir / "OUTLINE.md"), *(["--chrome", CHROME] if CHROME else []), *extra]
            return subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        r = run("good")
        self.assertEqual((r.returncode, r.stdout.splitlines()[-1:]), (0, ["0 problem(s), 0 warning(s)"]), r.stdout + r.stderr)
        r = run("bad")
        self.assertEqual((r.returncode, r.stdout.splitlines()[-1:]), (1, ["2 problem(s), 0 warning(s)"]), r.stdout + r.stderr)
        self.assertEqual(run("good", "--expect", "not there").returncode, 2)
        r = run("good", "--theme")
        self.assertIn("no accent picker", r.stdout)
        self.assertEqual([x["kind"] for x in json.loads(run("bad", "--json").stdout)], ["small", "small"])


if __name__ == "__main__":
    unittest.main()
