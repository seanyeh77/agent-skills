#!/usr/bin/env python3
"""python3 test_finish_deck.py: the one-file page and the PDF of finish_deck.py. The walk needs a built deck and is tried by hand."""
import importlib.util, re, subprocess, sys, tempfile, unittest
from pathlib import Path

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

    def test_the_template_reads_the_variable(self):
        self.assertIn("process.env.SINGLE_FILE", (SKILL / "templates/slidev/vite.config.ts").read_text())


if __name__ == "__main__":
    unittest.main()
