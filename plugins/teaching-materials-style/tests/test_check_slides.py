#!/usr/bin/env python3
# reads: skills/slidev-decks/scripts skills/slidev-decks/templates skills/slidev-decks/references
# waits
"""python3 test_check_slides.py: check_slides.py and new_deck.py --check on small made-up slides.

Starts itself again through uv when Playwright is missing, and uses the newest Chromium in Playwright's
cache, or the one named in CHROME. Without uv or Chromium it fails; a skipped check must not look like a pass.
"""
import concurrent.futures, contextlib, functools, glob, http.server, importlib.util, io, json, os, re, shutil, subprocess, sys, tempfile, threading, time, unittest
from pathlib import Path
from urllib.parse import quote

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
        self.each("wording", bad=[p % "同左", p % "同上", p % "（同上）", p % "同上，但不限時", p % "同上一列", p % "〃", p % "Same as above", p % "兩者相同。", p % "<b>兩者相同</b>"], good=[p % "不同左右", p % "同上下文切換", p % "同前綴的檔名", p % "Same as abovementioned", p % "兩者相同的部分合併計算", p % "同一組", p % "重點整理"])
        self.each("reference", bad=[p % "把上例的數字代入", p % "見前面的表"], good=[p % "以上例子都適用"])
        self.assertIn("reference", cs.WARNINGS)

    def click(self, body, action, settle=300):
        """Motion findings [kind, detail, text] of one click: `action` is the script the click runs."""
        self.page.set_content('<body style="margin:0;font-size:40px">' + SLIDE % body)
        self.page.evaluate(cs.MOTION_JS)
        self.page.evaluate("__motion.start()")
        self.page.evaluate("() => { const $ = (s) => document.querySelector(s); " + action + " }")
        return [r[:3] for r in self.page.evaluate("(ms) => __motion.finish(ms)", settle)]

    def clicks(self, body, action):
        return sorted({r[0] for r in self.click(body, action)})

    def played(self, body, action):
        """Kinds the frame-by-frame check finds in one click."""
        self.page.set_content('<body style="margin:0;font-size:40px">' + SLIDE % body)
        self.page.evaluate(cs.PLAY_JS)
        self.page.evaluate("__play.start(true)")
        self.page.evaluate("() => { const $ = (s) => document.querySelector(s); " + action + " }")
        return sorted({r["kind"] for r in self.page.evaluate("(ms) => __play.finish(ms)", 600)["found"]})

    # A step's part that is on (child 1) under its hidden group (0): at the click the group fades in while the part
    # fades out, so the part shows for a moment. The fix keeps the part off until its own step.
    GROUP = '<div id="g" style="opacity:0;transition:opacity .3s"><p id="a" style="transition:opacity .3s">result</p></div>'

    def test_ghost(self):
        self.assertEqual(self.played(self.GROUP, "$('#g').style.opacity = 1; $('#a').style.opacity = 0"), ["ghost"])
        self.assertEqual(self.played(self.GROUP, "$('#a').style.opacity = 0"), [])

    MARK = '<div id="m" style="position:absolute;width:200px;height:80px;border:5px solid #027874;transform:translate(1200px,100px);transition:opacity .3s,transform .35s;%s"></div>'

    def test_drift_and_jump(self):
        # the mark loses its place while it fades out, so it flies to the corner of the slide
        self.assertEqual(self.played(self.MARK % "", "$('#m').style.opacity = 0; $('#m').style.transform = 'none'"), ["drift"])
        self.assertEqual(self.played(self.MARK % "", "$('#m').style.opacity = 0"), [])
        # moved with no transition while still visible, then faded (ProcessStage's result on its way out)
        self.assertEqual(self.played(self.MARK % "transition:opacity .3s", "$('#m').style.opacity = 0; $('#m').style.transform = 'translate(200px,100px)'"), ["jump"])
        self.assertEqual(self.played(self.MARK % "", "$('#m').style.transform = 'translate(200px,100px)'"), [])

    # A figure centered with its caption: the caption gains a line for a moment (typing mixes two captions into
    # one long word), so the figure goes up and comes back.
    CENTER = ('<div style="height:1000px;display:flex;flex-direction:column;justify-content:center">'
              '<div id="b" style="width:300px;height:100px;background:#adf0c7"></div><p id="c">one line</p></div>')

    def test_bounce(self):
        self.assertEqual(self.played(self.CENTER, "$('#c').innerHTML = 'one<br>two'; setTimeout(() => $('#c').innerHTML = 'one line', 50)"), ["jump"])
        # a caption that stays longer moves the figure once, which is a layout change, not a jump
        self.assertEqual(self.played(self.CENTER, "$('#c').innerHTML = 'one<br>two'"), [])
        # a mark that goes and comes back over a transition is an animation
        self.assertEqual(self.played(self.MARK % "", "$('#m').style.transform = 'translate(1200px,160px)'; setTimeout(() => $('#m').style.transform = 'translate(1200px,100px)', 400)"), [])

    COLOR = '<p id="a" style="color:#0000;%s">text</p>'
    SHOW = "$('#a').style.color = '#171512'"

    def test_snap_color(self):
        self.assertEqual(self.click(self.COLOR % "", self.SHOW), [["snap", "color of p", "text"]])
        self.assertEqual(self.clicks(self.COLOR % "transition:color .1s", self.SHOW), ["snap"])
        self.assertEqual(self.clicks(self.COLOR % "transition:color .35s", self.SHOW), [])
        # inherited: the transition is on the parent
        self.assertEqual(self.clicks('<div id="a" style="color:#999;transition:color .35s"><p>text</p></div>', self.SHOW), [])

    def test_snap_opacity(self):
        for css, want in (("", ["snap"]), ("transition:opacity .1s", ["snap"]), ("transition:opacity .35s", [])):
            with self.subTest(css):
                self.assertEqual(self.clicks(f'<div id="a" style="opacity:0;{css}"><p>text</p></div>', "$('#a').style.opacity = 1"), want)
                self.assertEqual(self.clicks(f'<div id="a" style="{css}"><p>text</p></div>', "$('#a').style.opacity = 0"), want)
        # what leaves may be a little faster than what comes
        for old, new, want in ((1, 0, []), (0, 1, ["snap"])):
            self.assertEqual(self.clicks(f'<p id="a" style="opacity:{old};transition:opacity .12s">text</p>', f"$('#a').style.opacity = {new}"), want)
        # a whole group is one finding, named after the element that changed
        self.assertEqual(self.click('<div id="a" class="g" style="opacity:0"><p>one</p><p>two</p></div>', "$('#a').style.opacity = 1"),
                         [["snap", "opacity of div.g", "onetwo"]])

    def test_snap_fill_stroke_and_background(self):
        svg = '<svg width="1800" height="800"><rect id="a" width="900" height="500" style="fill:#eee;stroke:#333;stroke-width:2;%s"/></svg>'
        for change in ("fill = '#6eea9e'", "stroke = '#c53228'", "strokeWidth = '5px'"):
            with self.subTest(change):
                self.assertEqual(self.clicks(svg % "", "$('#a').style." + change), ["snap"])
                self.assertEqual(self.clicks(svg % "transition:all .35s", "$('#a').style." + change), [])
        box = '<div id="a" style="width:300px;height:99px;background:#fff;%s"></div>'
        self.assertEqual(self.clicks(box % "", "$('#a').style.background = '#6eea9e'"), ["snap"])
        self.assertEqual(self.clicks(box % "transition:background-color .35s", "$('#a').style.background = '#6eea9e'"), [])

    def test_snap_of_elements_that_come_and_go(self):
        style = "<style>@keyframes in { from { opacity: 0 } } .in { animation: in .3s }</style>"
        add = "$('#a').insertAdjacentHTML('beforeend', '<p class=\"%s\">new</p>')"
        self.assertEqual(self.click('<div id="a"><p>old</p></div>', add % ""), [["snap", "opacity of p", "new"]])
        self.assertEqual(self.clicks(style + '<div id="a"><p>old</p></div>', add % "in"), [])
        self.assertEqual(self.clicks('<p>old</p><p id="a" style="display:none">new</p>', "$('#a').style.display = ''"), ["snap"])
        self.assertEqual(self.clicks('<svg width="1800" height="800">\n <text y="50">one</text>\n <!----> <text y="99" id="a" style="display:none">two</text>\n</svg>',
                                     "$('#a').style.display = ''"), ["snap"])
        self.assertEqual(self.clicks('<p>old</p><p id="a">gone</p>', "$('#a').remove()"), ["snap"])

    def test_no_snap_for_script_driven_fade(self):
        fade = "const t0 = performance.now(); const f = () => { const k = Math.min(1, (performance.now() - t0) / %d); $('#a').style.opacity = k; if (k < 1) requestAnimationFrame(f) }; f()"
        self.assertEqual(self.clicks('<p id="a" style="opacity:0">text</p>', fade % 400), [])
        self.assertEqual(self.clicks('<p id="a" style="opacity:0">text</p>', fade % 60), ["snap"])

    def test_text_replacement_is_no_snap(self):
        self.assertEqual(self.clicks('<p id="a">Step 1 of 4</p>', "$('#a').textContent = 'Step 2 of 4'"), [])
        self.assertEqual(self.clicks('<p id="a">one <b>bold</b> caption</p>', "$('#a').innerHTML = 'another <code>caption</code> here'"), [])
        self.assertEqual(self.clicks('<div class="term"><pre id="a" class="term-body"><div>$ ls</div></pre></div>', "$('#a').innerHTML = '<div>$ ls</div><div>a.txt</div>'"), [])
        self.assertEqual(self.clicks('<canvas id="a" width="900" height="600"></canvas>', "$('#a').style.opacity = .5"), [])
        stack = """<style>.o{grid-area:1/1;opacity:0;visibility:hidden;transition:opacity .15s, visibility 0s .15s}
          .cur{opacity:1;visibility:visible;transition:opacity .3s .15s, visibility 0s .15s}</style>
          <div style="display:grid"><p class="o cur" id="a">one line</p><p class="o" id="b">another line</p></div>"""
        self.assertEqual(self.clicks(stack, "$('#a').classList.remove('cur'); $('#b').classList.add('cur')"), [])

    def test_shift(self):
        fig = '<div id="a" style="height:200px;%s"></div><p>caption</p>'
        self.assertEqual(self.click(fig % "", "$('#a').style.height = '225px'"), [["shift", "p moves 25 px", "caption"]])
        # pushed slowly by something else is still pushed
        self.assertEqual(self.clicks(fig % "transition:height .35s", "$('#a').style.height = '225px'"), ["shift"])
        self.assertEqual(self.clicks(fig % "", "$('#a').style.height = '200.6px'"), [])
        self.assertEqual(self.clicks(fig % "", "$('#a').style.height = '225px'; $('p').textContent = 'other'"), [])

    def test_shift_of_a_frame_whose_words_change(self):
        focus = '<div style="display:grid;grid-template-columns:%s 1fr"><p id="a">one</p><div id="b" style="border-left:3px solid #333">first</div></div>'
        change = "$('#a').style.fontWeight = 700; $('#b').textContent = 'second'"
        self.assertEqual(self.clicks(focus % "max-content", change), ["shift"])
        self.assertEqual(self.clicks(focus % "440px", change), [])
        # drawn again, with an animation of its own
        again = "$('#a').style.fontWeight = 700; $('#b').outerHTML = '<div style=\"border-left:3px solid #333;animation:in .25s\">second</div>'"
        style = "<style>@keyframes in { from { opacity: 0; transform: translateY(12px) } }</style>"
        self.assertEqual(self.clicks(style + focus % "max-content", again), ["shift"])
        self.assertEqual(self.clicks(style + focus % "440px", again), [])

    def test_dense_figure_is_a_warning(self):
        fig = '<div class="sd" style="font-size:24px"><p>WORDS</p><p style="visibility:hidden">' + "word " * 200 + '</p></div>'
        self.each("dense", bad=[fig.replace("WORDS", "word " * 120)], good=[fig.replace("WORDS", "word " * 100)])
        self.assertIn("dense", cs.WARNINGS)

    def camera(self, top, scale=2, on="on"):
        """A screenshot of 1000 x 500 with a row of ten buttons at y 100 to 140, zoomed inside a window of 1400 x 700."""
        buttons = "".join(f"<rect x='{60 + 90 * i}' y='100' width='60' height='40' fill='white' stroke='black' stroke-width='2'/>" for i in range(10))
        svg = f"<svg xmlns='http://www.w3.org/2000/svg' width='1000' height='500'><rect width='1000' height='500' fill='white'/>{buttons}</svg>"
        return ('<div class="cam" style="position:absolute;left:80px;top:200px;width:1400px;height:700px;overflow:hidden">'
                f'<div class="cam-page" style="position:absolute;left:0;top:0;width:1000px;height:500px;transform-origin:0 0;transform:scale({scale})">'
                f'<img class="on" alt="buttons" style="position:absolute;width:100%;height:100%" src="data:image/svg+xml,{quote(svg)}">'
                f'<div class="cam-hl {on}" style="position:absolute;box-sizing:border-box;border:2px solid #027874;left:20px;top:{top}px;width:960px;height:200px"></div></div></div>')

    def test_every_copy_button_copies_the_plain_text(self):
        """The real copy.js and motion.css on the markup of a code block, a Magic Move block and a terminal line."""
        t = cs.Path(nd.TEMPLATES)
        block = '<div class="slidev-code-wrapper"><pre class="slidev-code">%s</pre><button class="slidev-code-copy"><svg></svg></button></div>'
        cases = ((block % '<code><span class="line">{ &lt;b&gt;</span>\n<span class="line">}</span></code>', "{ <b>\n}"),
                 (block % '<span>a</span><span class="x-leave-to">old</span><br><span>b</span><br>', "a\nb"),
                 ('<div class="term"><span class="cl">$ ls &quot;a&quot;<button class="slidev-code-copy" data-copy="ls &quot;a&quot;"></button></span></div>', 'ls "a"'))
        body = "".join(f'<div style="position:relative;height:120px">{c}</div>' for c, _ in cases)
        page = self.browser.new_page()
        self.addCleanup(page.close)
        page.route("**/*", lambda r: r.fulfill(content_type="text/html", body=f"<style>{(t / 'styles/motion.css').read_text()}"
                   f".cl, .slidev-code-wrapper {{ position: relative; display: block }}</style><div class='slidev-layout'>{body}</div>"))
        # http from another computer: no clipboard API, the text goes through a selected field
        page.goto("http://slides.test/")
        page.evaluate("document.addEventListener('copy', () => window.got = document.activeElement.value)")
        page.add_script_tag(content=(t / "utils/copy.js").read_text(), type="module")
        page.wait_for_function("window.__copyButtons")
        for i, (_, text) in enumerate(cases):
            with self.subTest(text):
                button = page.locator(".slidev-code-copy").nth(i)
                button.locator("xpath=..").hover()
                page.wait_for_function("(b) => getComputedStyle(b).opacity === '1'", arg=button.element_handle())
                button.click()
                page.wait_for_function("(b) => b.classList.contains('done')", arg=button.element_handle())
                self.assertEqual(page.evaluate("[window.got, document.activeElement.tagName]"), [text, "BODY"])
        for url in ("#/presenter/3", "#/print", "?print#/1", "#/3"):
            with self.subTest(url):
                page.goto("about:blank")
                page.goto("http://slides.test/" + url)
                page.add_script_tag(content=(t / "utils/copy.js").read_text(), type="module")
                page.wait_for_function("window.__copyButtons")
                page.mouse.move(50, 50)
                page.mouse.move(60, 90)
                self.assertEqual(page.locator(".slidev-code-copy").first.is_visible(), url == "#/3")

    def test_a_long_note_is_a_warning(self):
        for text, bad in (("字" * 37, True), ("word " * 16, True), ("字" * 36, False), ("word " * 14, False)):
            self.assertEqual("note" in self.kinds(f'<p class="tb-note-text" style="font-size:26px">{text}</p>'), bad, text)
        self.assertIn("note", cs.WARNINGS)

    def test_frame_through_the_controls_of_a_screenshot_is_a_warning(self):
        self.each("frame", bad=[self.camera(120), self.camera(138)], good=[self.camera(80), self.camera(160), self.camera(120, on="")])
        self.assertIn("frame", cs.WARNINGS)

    def test_zoomed_screenshot_is_cut_on_purpose(self):
        self.assertEqual(self.kinds('<h1 class="tb-title">Title</h1>' + self.camera(80, scale=3)), [])
        # only the picture may be larger than its window; the window itself still has to fit
        self.assertIn("outside", self.kinds(self.camera(80).replace("left:80px", "left:900px")))

    def test_movement_on_purpose_is_no_shift(self):
        bar = '<svg width="1800" height="800"><rect id="a" y="9" height="80" style="x:0px;width:200px;%s"/></svg>'
        move = "$('#a').style.x = '600px'; $('#a').style.width = '300px'"
        self.assertEqual(self.clicks(bar % "transition:x .6s, width .6s", move), [])
        self.assertEqual(self.clicks(bar % "", move), ["shift"])
        card = '<div id="a" style="%s"><p>text</p></div>'
        self.assertEqual(self.clicks(card % "transition:transform .35s", "$('#a').style.transform = 'translateX(200px)'"), [])
        self.assertEqual(self.clicks('<div data-busy id="a" style="height:200px"></div><div data-busy><p>text</p></div>',
                                     "$('#a').style.height = '300px'; setTimeout(() => document.querySelectorAll('[data-busy]').forEach(e => e.removeAttribute('data-busy')), 300)"), [])

    def test_text_that_stays_in_a_changing_box_is_no_shift(self):
        line = '<pre class="slidev-code"><span id="a" style="display:block;transition:background-color .35s"><span>return 0</span></span></pre>'
        self.assertEqual(self.clicks(line, "$('#a').style.cssText += 'margin:0 -32px;padding:0 32px;background:#e3f2ef'"), [])
        for align in ("left", "center"):
            self.assertEqual(self.clicks(f'<p id="a" style="text-align:{align}">the same text</p>', "$('#a').style.fontWeight = 700"), [])

    def test_a_code_line_changes_only_its_colour(self):
        """{1-2|4} with the real styles: a line that lost its mark shrank to its text while its colour still faded"""
        t = cs.Path(nd.TEMPLATES)
        css = re.sub('@import "[^"]+"[^;]*;', "", (t / "textbook/styles/theme.css").read_text()) + (t / "styles/motion.css").read_text()
        lines = "\n".join(f'<span class="line"><span>{x}</span></span>' if x else '<span class="line"></span>' for x in ("int fd;", "fd = open(path);", "", "return fd;"))
        for static in (False, True):
            self.page.set_content(f'<style>{css}</style><div class="slidev-layout" style="width:1920px"><div class="slidev-code-wrapper">'
                                  f'<pre class="shiki slidev-code" style="width:900px"><code>{lines}</code></pre></div></div>')
            first, frames, last = self.page.evaluate("""async (still) => {
                const lines = [...document.querySelectorAll('.line')]
                const mark = on => lines.forEach((l, i) => ['highlighted', 'dishonored'].forEach((c, k) =>
                    [c, 'slidev-code-' + c].forEach(x => l.classList.toggle(x, on.includes(i) === !k))))
                const boxes = () => lines.map(l => { const q = l.getBoundingClientRect(); return [q.left, q.top, q.width, q.height].map(Math.round) })
                const colour = () => getComputedStyle(lines[0]).backgroundColor
                if (still) return [getComputedStyle(lines[0]).display, [], '']
                mark([0, 1]); await new Promise(r => setTimeout(r, 600))
                const first = [boxes(), colour()], frames = []
                mark([3])
                for (const end = performance.now() + 600; performance.now() < end;) { await new Promise(requestAnimationFrame); frames.push([boxes(), colour()]) }
                return [first, frames, frames.at(-1)]
            }""", static)
            if static:      # a block without steps keeps the layout of the theme
                self.assertEqual(first, "inline")
                continue
            self.assertEqual({str(b) for b, _ in frames}, {str(first[0])})
            self.assertEqual(len({b[2] for b in first[0]}), 1)
            self.assertNotEqual(first[1], last[1])
            self.assertGreater(len({c for _, c in frames}), 3)      # it fades

    def test_checks_wait_for_the_end_of_a_playback(self):
        play = "setTimeout(() => { $('#b').style.opacity = 1; $('#a').removeAttribute('data-busy') }, 2000)"
        body = '<div id="a" data-busy><p id="b" style="opacity:0;transition:opacity .35s">result</p></div>'
        t0 = time.monotonic()
        self.assertEqual(self.clicks(body, play), [])
        self.assertTrue(2.3 < time.monotonic() - t0 < 5)
        self.assertEqual(self.page.evaluate("getComputedStyle(document.querySelector('#b')).opacity"), "1")
        # timed phases without data-busy: up to 250 ms apart they are followed too
        phases = "let n = 0; const id = setInterval(() => { $('#a').textContent = 'phase ' + ++n; if (n === 8) clearInterval(id) }, 200)"
        self.assertEqual(self.clicks('<p id="a">phase 0</p>', phases), [])
        self.assertEqual(self.page.inner_text("#a"), "phase 8")

    def test_a_blinking_cursor_does_not_hold_the_check(self):
        t0 = time.monotonic()
        self.assertEqual(self.clicks('<style>@keyframes b { 50% { opacity: 0 } }</style><p>$ <i style="display:inline-block;width:20px;height:40px;background:#027874;animation:b 1s step-end infinite"></i></p>', ""), [])
        self.assertLess(time.monotonic() - t0, 2)

    def test_overlap(self):
        def two(a, b):
            box = '<div style="position:absolute;width:300px;height:200px;font-size:40px;%s">text</div>'
            return box % ("left:100px;top:100px;background:#eee;" + a) + box % ("left:350px;top:250px;" + b)
        self.each("overlap", bad=[two("", "background:#fff;border:2px solid #333"), two("", "background:#ddd")],
                  good=[two("", "border:5px solid #027874"), two("", "background:#ddd;opacity:0"), two("", "background:#ddd;left:399px"),
                        two("", "background:#ddd;visibility:hidden"), two("", ""),
                        '<div style="position:absolute;inset:0;background:#fff"></div><div style="position:absolute;bottom:0;width:900px;height:7px;background:#027874"></div>',
                        '<div style="background:#eee;width:500px;height:300px"><div style="background:#fff;width:300px;height:200px"></div></div>',
                        # the marker around a cell
                        '<div style="position:relative"><div style="width:300px;height:96px;background:#eee"></div>'
                        '<div style="position:absolute;inset:0 auto auto 0;width:300px;height:96px;border:5px solid #027874"></div></div>'])
        self.assertNotIn("overlap", cs.WARNINGS)

    def test_code_line_past_its_box(self):
        def code(text, css=""):
            return f'<pre class="slidev-code" style="width:400px;overflow:auto;font:31px monospace;{css}"><code><span class="line">{text}</span></code></pre>'
        self.each("clipped", bad=[code("x" * 40)], good=[code("x" * 10), code("x" * 10 + " " * 40), code("x" * 40, "visibility:hidden")])
        self.assertNotIn("clipped", cs.WARNINGS)

    def test_content_over_title_or_footer(self):
        def slide(top, left, tag='p', css=""):
            return ('<div class="slidev-layout"><h1 style="position:absolute;margin:0;left:80px;top:70px;width:1760px;font-size:54px">Title</h1>'
                    f'<{tag} class="{"slidev-code" if tag == "pre" else ""}" style="position:absolute;margin:0;font-size:31px;left:{left}px;top:{top}px;{css}">text</{tag}></div>'
                    '<div class="tb-foot" style="position:absolute;left:80px;right:80px;top:1010px;font-size:18px">Deck 1 / 2</div>')
        self.each("covers", bad=[slide(90, 100), slide(100, 80, "pre"), slide(990, 100), slide(600, 80, "pre", "height:430px")],
                  # beside a short title, below it, just above the footer, hidden
                  good=[slide(90, 1500), slide(200, 80), slide(960, 80), slide(600, 80, "pre", "height:400px"), slide(90, 100, "p", "opacity:0")])
        self.assertNotIn("covers", cs.WARNINGS)
        # a figure pushed up by the line under it: its words are on the title, the line is on the footer
        def figure(up, line):
            return ('<div class="slidev-layout tb-figure"><h1 style="position:absolute;margin:0;left:80px;top:70px;font-size:54px">A long title here</h1>'
                    f'<div class="fig-body"><svg style="position:absolute;left:80px;top:{up}px" width="1760" height="800"><text x="20" y="40" font-size="24">rank 0</text></svg>'
                    f'<p class="after" style="position:absolute;margin:0;left:80px;top:{line}px;font-size:34px">after</p></div></div>'
                    '<div class="tb-foot" style="position:absolute;left:80px;right:80px;top:1010px;font-size:18px">Deck 1 / 2</div>')
        self.each("covers", bad=[figure(85, 900), figure(150, 990)], good=[figure(150, 950)])
        # a table that grew into the note column
        def table(width, note="tb-note-text"):
            return (f'<div class="slidev-layout textbook"><table style="position:absolute;left:80px;top:200px;width:{width}px;font-size:34px"><tr><td>A cell with words</td></tr></table>'
                    f'<aside class="tb-note" style="position:absolute;left:1500px;top:200px;width:330px;font-size:30px"><p class="{note}" style="margin:0">a note</p></aside></div>')
        self.each("covers", bad=[table(1500)], good=[table(1400), table(1500, 'tb-note-off" hidden="')])

    def test_number_broken_in_two(self):
        def note(text, width, css=""):
            return f'<p style="font-size:30px;width:{width}px;{css}">{text}</p>'
        self.each("amount", bad=[note("27 %", 50), note("9\u201342 %", 60), note("9\u201342 %", 75), note("20.5 ms", 70), note("1,024 KiB", 80)],
                  good=[note("27 %", 300), note("27 %", 50, "white-space:nowrap"), note("27 %", 50, "visibility:hidden"),
                        # other words may go to the next line, and code breaks where it likes
                        note("27 programs", 60), note("ranks 27", 60), note("in 2026 some", 100), '<pre class="term-body" style="font-size:29px;width:50px;white-space:pre-wrap">27 %</pre>'])
        self.assertIn("amount", cs.WARNINGS)

    def test_terminal_sizes(self):
        def term(cls, px):
            return f'<div class="term{cls}"><pre class="term-body" style="font-size:{px}px">$ ls</pre></div>'
        self.each("size", bad=[term("", 40), term(" big", 29), term(" big", 46)], good=[term("", 29), term(" big", 40)])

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

    def test_change_column(self):
        head = "| # | title | animated | 變化 | clicks |\n|---|---|---|---|---|\n| 1 | Cover | static: cover |  | 0 |\n"
        for cell, want in (("出現", ([], 0)), ("標示、移動", ([], 0)), ("move", ([], 0)), ("", (["change"], 1)), ("出現、飛入", (["change"], 1))):
            with self.subTest(cell):
                self.assertEqual(self.both(head + f"| 2 | Flow | animated | {cell} | 2 |\n", {1: 0, 2: 2}), want)

    def test_both_scripts_know_the_same_words(self):
        self.assertEqual(cs.CHANGES, set(nd.CHANGES) | set(nd.CHANGES.values()))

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
                           ("| 1 | 在終端機啟動 | animated | 1 | 舉例 |", ["command-page.md"]),
                           ("| 1 | 結果 | static: 一個數字 | 0 | results/a.csv |", []),
                           ("| 1 | 流程 | animated | 1 | 舉例 |", [])):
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

    def decks(self, **pages):
        """run(DECK, OPTION...): check_slides.py on one of these pages, started at once: .result() waits for it"""
        for deck, page in pages.items():
            (self.dir / deck).mkdir()
            (self.dir / deck / "index.html").write_text(page, encoding="utf-8")
        (self.dir / "OUTLINE.md").write_text(TABLE, encoding="utf-8")

        class Quiet(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *a):
                pass
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(self.dir)))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)

        pool = concurrent.futures.ThreadPoolExecutor(4)
        self.addCleanup(pool.shutdown)

        def run(deck, *extra):
            cmd = [sys.executable, "-B", str(SCRIPTS / "check_slides.py"), f"http://127.0.0.1:{srv.server_port}/{deck}/",
                   "--settle", "50", "--outline", str(self.dir / "OUTLINE.md"), *(["--chrome", CHROME] if CHROME else []), *extra]
            return pool.submit(subprocess.run, cmd, capture_output=True, text=True, timeout=60)
        return run

    def test_exit_codes_on_a_whole_deck(self):
        """A page that moves like Slidev: slide 1, then slide 2 with two clicks."""
        page = """<meta charset=utf-8><body style="margin:0;font-size:40px"><script>
          const states = ['1', '2', '2?clicks=1', '2?clicks=2']; let i = 0
          const show = () => { document.body.innerHTML = [1, 2].map(n => `<div class="slidev-page-${n}" style="width:1920px;height:1080px;position:absolute;${+states[i][0] === n ? '' : 'display:none'}"><p>slide ${n}</p>%s</div>`).join('') }
          show(); addEventListener('keydown', () => { if (i < 3) { i++; location.hash = '#/' + states[i]; show() } })
        </script>"""
        run = self.decks(good=page % "", bad=page % '<p style="color:#000;font-size:12px">tiny</p>')
        good, bad, other, theme, as_json = run("good"), run("bad"), run("good", "--expect", "not there"), run("good", "--theme"), run("bad", "--json")
        r = good.result()
        self.assertEqual((r.returncode, r.stdout.splitlines()[-1:]), (0, ["0 problem(s), 0 warning(s)"]), r.stdout + r.stderr)
        r = bad.result()
        self.assertEqual((r.returncode, r.stdout.splitlines()[-1:]), (1, ["2 problem(s), 0 warning(s)"]), r.stdout + r.stderr)
        self.assertEqual(other.result().returncode, 2)
        self.assertIn("no accent picker", theme.result().stdout)
        self.assertEqual([x["kind"] for x in json.loads(as_json.result().stdout)], ["small", "small"])

    def test_several_tabs_find_what_one_finds(self):
        """Twelve slides that also open by their address, the last slide included."""
        many = """<meta charset=utf-8><body style="margin:0;font-size:40px"><script>
          const at = () => +(location.hash.match(/\\d+/) ?? [1])[0]
          const show = () => { document.body.innerHTML = at() === %d ? '' : `<div class="slidev-page-${at()}" style="width:1920px;height:1080px"><p>slide ${at()}</p>${at() %% 4 ? '' : '<p style="font-size:12px">tiny</p>'}</div>` }
          show(); addEventListener('hashchange', show)
          addEventListener('keydown', () => { if (at() < 12) { location.hash = '#/' + (at() + 1); show() } })
        </script>"""
        run = self.decks(many=many % 0, gap=many % 7)
        runs, gaps = [run("many", "--json", "--jobs", n) for n in "13"], [run("gap", "--jobs", n) for n in "13"]
        small = [[x["slide"] for x in json.loads(r.result().stdout) if x["kind"] == "small"] for r in runs]
        self.assertEqual(small, [[4, 8, 12]] * 2)
        for r in (g.result() for g in gaps):
            self.assertEqual((r.returncode, r.stderr.strip()), (2, "slide 7: not found"))

    def test_motion_of_a_whole_deck(self):
        """Slide 2 of "moves": a result that switches on at click 1 and a figure that grows at both clicks.
        "still" shows another end state to a viewer with reduced motion."""
        moves = """<meta charset=utf-8><body style="margin:0;font-size:40px">
          <div class="slidev-page-1" style="width:1920px;height:1080px"><p>slide 1</p></div>
          <div class="slidev-page-2" style="width:1920px;height:1080px;display:none"><p id="r" style="opacity:0;transition:opacity %s">result</p><div id="f" style="height:100px"></div><p>caption</p></div>
          <script>
          const states = ['1', '2', '2?clicks=1', '2?clicks=2'], $ = (s) => document.querySelector(s); let i = 0
          addEventListener('keydown', () => { if (i === 3) return; i++; location.hash = '#/' + states[i]
            if (i === 1) { $('.slidev-page-1').style.display = 'none'; $('.slidev-page-2').style.display = '' }
            if (i === 2) $('#r').style.opacity = 1
            if (i > 1 && %s) $('#f').style.height = 100 + 20 * i * i + 'px' })
        </script>"""
        run = self.decks(moves=moves % ("0s", "true"), still=moves % (".35s", "matchMedia('(prefers-reduced-motion: reduce)').matches"))
        moved, still, reduced = run("moves", "--json"), run("still"), run("still", "--reduced-motion", "--json")
        self.assertEqual([(x["slide"], x["click"], x["kind"], x["detail"], x["text"]) for x in json.loads(moved.result().stdout)],
                         [(2, "1,2", "shift", "p moves 100 px", "caption"), (2, "1", "snap", "opacity of p", "result")])
        self.assertEqual(still.result().returncode, 0)
        self.assertEqual({x["kind"] for x in json.loads(reduced.result().stdout)}, {"reduced"})


if __name__ == "__main__":
    unittest.main()
