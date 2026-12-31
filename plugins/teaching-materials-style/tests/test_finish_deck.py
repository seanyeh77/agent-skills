#!/usr/bin/env python3
# reads: skills/slidev-decks/scripts skills/slidev-decks/templates
"""python3 test_finish_deck.py: the one-file page and the PDF of finish_deck.py. The walk needs a built deck and is tried by hand."""
import contextlib, importlib.util, io, json, os, re, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
SKILL = Path(__file__).resolve().parent.parent / "skills" / "slidev-decks"
spec = importlib.util.spec_from_file_location("finish_deck", SKILL / "scripts" / "finish_deck.py")
fd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fd)


class Finish(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def test_pictures_go_into_the_page(self):
        (self.dir / "img").mkdir()
        (self.dir / "a.png").write_bytes(b"A")
        (self.dir / "img" / "a.png").write_bytes(b"B")
        (self.dir / "notes.txt").write_text("x")
        page = '<link rel="icon" href="https://cdn/x.png"><link rel="stylesheet" href="s.css">"./a.png" "/a.png" {src:"img/a.png"} url(a.png) "ba.png" the file a.png'
        self.assertEqual(fd.inline(page, self.dir),
                         '<link rel="stylesheet" href="s.css">"data:image/png;base64,QQ==" "data:image/png;base64,QQ==" '
                         '{src:"data:image/png;base64,Qg=="} url(data:image/png;base64,QQ==) "ba.png" the file a.png')
        self.assertEqual(fd.inline("x", self.dir / "none"), "x")

    def test_pdf_places(self):
        """Every number of the xref table points at its object, and startxref at the table."""
        fd.pdf([b"one", b"second"], self.dir / "x.pdf")
        data = (self.dir / "x.pdf").read_bytes()
        table = data.index(b"\nxref\n") + 1
        self.assertEqual(int(re.search(rb"startxref\n(\d+)", data)[1]), table)
        places = [int(x) for x in re.findall(rb"(\d{10}) 00000 n ", data)]
        self.assertEqual(len(places), 8)
        for i, at in enumerate(places, 1):
            self.assertTrue(data[at:].startswith(b"%d 0 obj\n" % i), i)
        self.assertIn(b"/Count 2 /Kids [3 0 R 6 0 R]", data)
        self.assertIn(b"/Length 6 >>\nstream\nsecond\nendstream", data)

    def test_a_missing_deck_is_named(self):
        r = subprocess.run([sys.executable, "-B", str(SKILL / "scripts" / "finish_deck.py"), str(self.dir / "no.md")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)
        self.assertIn("no.md does not exist", r.stderr)

    def run_it(self, *args):
        (self.dir / "a.md").write_text("# A")
        return subprocess.run([sys.executable, "-B", str(SKILL / "scripts" / "finish_deck.py"), str(self.dir / "a.md"), *args], capture_output=True, text=True)

    def test_export_choices(self):
        r = self.run_it("--export", "pdf,gif")
        self.assertEqual(r.returncode, 2)
        self.assertIn("no gif; it knows pdf, pdf-clicks, png, pptx,", r.stderr)
        for args in (["--export", "none"], ["--export", "pdf,pdf-pictures"], ["--shots", "x"]):
            self.assertIn("--export-only needs", self.run_it("--export-only", *args).stderr, args)

    def test_export_calls_slidev(self):
        """With an npx that writes down its options; the third format fails."""
        npx = self.dir / "npx"
        npx.write_text(f"#!{sys.executable}\nimport sys, pathlib\na = sys.argv\nopen({str(self.dir / 'calls')!r}, 'a').write(' '.join(a[1:]) + '\\n')\n"
                       "if 'pptx' in a: sys.exit('it broke')\npathlib.Path(a[a.index('--output') + 1]).write_text('x')\n")
        npx.chmod(0o755)
        out, said = self.dir / "out", io.StringIO()
        out.mkdir()
        with mock.patch.dict(os.environ, PATH=f"{self.dir}:{os.environ['PATH']}"), contextlib.redirect_stdout(said), contextlib.redirect_stderr(said):
            self.assertEqual(fd.export(self.dir, "a", ["pdf-clicks", "md", "pptx"], out, "/chrome"), 1)
        calls = (self.dir / "calls").read_text().splitlines()
        self.assertTrue((out / "a-clicks.pdf").exists() and (out / "a-md" / "slides.md").exists())
        self.assertEqual(len(calls), 3)
        self.assertIn("--with-clicks=true", calls[0])
        self.assertIn("export pptx failed", said.getvalue())
        self.assertIn("it broke", said.getvalue())
        for name, (_, *options) in fd.EXPORTS.items():      # a tall page of all slides gives blank pictures
            self.assertEqual("--per-slide" in options, name in ("png", "pptx", "md"), name)

    def test_a_timeout_is_tried_again(self):
        """The first call waits for ever; any other error is final (test_export_calls_slidev)."""
        npx = self.dir / "npx"
        npx.write_text(f"#!{sys.executable}\nimport sys, pathlib\na, n = sys.argv, pathlib.Path({str(self.dir / 'n')!r})\n"
                       "if not n.exists(): n.touch(); sys.exit(\"name: 'TimeoutError'\")\npathlib.Path(a[a.index('--output') + 1]).write_text('x')\n")
        npx.chmod(0o755)
        with mock.patch.dict(os.environ, PATH=f"{self.dir}:{os.environ['PATH']}"), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(fd.export(self.dir, "a", ["pdf"], self.dir, "/chrome"), 0)

    def test_the_export_waits_for_the_requests_itself(self):
        """With a stand-in for Playwright whose own "networkidle" never comes, as with several animations on a page"""
        fake = self.dir / "node_modules" / "playwright-chromium"
        fake.mkdir(parents=True)
        (fake / "index.js").write_text("""
const { EventEmitter } = require('node:events')
class Page extends EventEmitter {
  mainFrame() { return 'main' }
  async goto(url, { waitUntil }) {
    if (waitUntil === 'networkidle') await new Promise(() => {})
    const r = main => ({ isNavigationRequest: () => main, frame: () => 'main', url: () => 'x.js' })
    this.emit('request', r(false))          // lost in the reload that follows
    const document = r(true)
    this.emit('request', document)
    this.emit('requestfinished', document)
    const slow = r(false)
    this.emit('request', slow)
    if (url !== 'stuck') setTimeout(() => { this.ready = true; this.emit('requestfinished', slow) }, 300)
  }
  async waitForLoadState(s) { if (s === 'networkidle') await new Promise(() => {}); return s }
}
exports.chromium = { launch: async () => ({ newContext: async () => ({ newPage: async () => new Page() }) }) }
""")
        (self.dir / "settle.cjs").write_text(fd.SETTLE)
        (self.dir / "use.cjs").write_text("""
const { chromium } = require('playwright-chromium')
setTimeout(() => { console.log('hangs'); process.exit(1) }, 8000).unref()
const keep = setInterval(() => {}, 100)
;(async () => {
  const page = await (await (await chromium.launch()).newContext()).newPage()
  const seen = [page.listenerCount('request')]
  await page.goto('ok', { waitUntil: 'networkidle', timeout: 5000 }).catch(e => seen.push(e.name))
  seen.push(page.ready)
  await page.waitForLoadState('networkidle')
  seen.push(await page.waitForLoadState('load'))
  await page.goto('stuck', { waitUntil: 'networkidle', timeout: 1500 }).catch(e => seen.push(e.name))
  console.log(seen.join(' '))
  clearInterval(keep)
})()
""")
        r = subprocess.run(["node", "--require", "./settle.cjs", "use.cjs"], cwd=self.dir, capture_output=True, text=True, timeout=30)
        self.assertEqual(r.stdout.strip(), "1 true load TimeoutError", r.stderr)

    def test_the_newest_headless_shell(self):
        """Chrome itself hangs on the tall page of slidev export"""
        for name in ("chromium_headless_shell-99/chrome-linux/headless_shell", "chromium_headless_shell-1255/chrome-headless-shell-linux64/chrome-headless-shell",
                     "chromium_headless_shell-1255/chrome-headless-shell-linux64/headless_shell.pak"):
            (self.dir / name).parent.mkdir(parents=True, exist_ok=True)
            (self.dir / name).touch()
        self.assertEqual(fd.headless_shell(str(self.dir / "chromium-1260/chrome-linux64/chrome")),
                         str(self.dir / "chromium_headless_shell-1255/chrome-headless-shell-linux64/chrome-headless-shell"))
        self.assertEqual(fd.headless_shell("/usr/bin/chromium"), "/usr/bin/chromium")

    def test_downloads(self):
        """png becomes a zip, a format that fails is left out, and index.json names what is there."""
        def export(root, deck, kinds, out, chrome):
            path = out / (deck + fd.EXPORTS[kinds[0]][0])
            (path if kinds[0] == "png" else path.parent).mkdir(exist_ok=True)
            (path / "1.png" if kinds[0] == "png" else path).write_text("x")
            return int(kinds[0] == "pptx")
        said, out = io.StringIO(), self.dir / "downloads"
        with mock.patch.object(fd, "export", export), mock.patch.dict(os.environ, GITHUB_ACTIONS="1"), contextlib.redirect_stdout(said):
            self.assertEqual(fd.downloads(self.dir, "a", ["md", "pptx", "png", "pdf", "html"], out, None, False), ["html", "pptx"])
        self.assertIn("::warning::a: no download of html, pptx", said.getvalue())
        self.assertEqual([f["file"] for f in json.loads((out / "index.json").read_text())], ["a.pdf", "a-png.zip", "a-md.zip"])
        self.assertEqual(sorted(p.name for p in out.iterdir()), ["a-md.zip", "a-png.zip", "a.pdf", "index.json"])
        self.assertEqual(set(fd.DOWNLOADS), {"html", *fd.EXPORTS})
        self.assertIn("--downloads checks nothing", self.run_it("--downloads", "x", "--shots", "y").stderr)

    def test_the_template_reads_the_variable(self):
        self.assertIn("process.env.SINGLE_FILE", (SKILL / "templates/slidev/vite.config.ts").read_text())


if __name__ == "__main__":
    unittest.main()
