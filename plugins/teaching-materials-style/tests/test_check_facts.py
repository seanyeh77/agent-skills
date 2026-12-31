#!/usr/bin/env python3
# reads: skills/slidev-decks/scripts/check_facts.py
"""python3 test_check_facts.py: the words of a slide, and the ledger FACTS-<deck>.json compared with them."""
import contextlib, importlib.util, io, json, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

sys.dont_write_bytecode = True
SCRIPT = Path(__file__).resolve().parent.parent / "skills" / "slidev-decks" / "scripts" / "check_facts.py"
spec = importlib.util.spec_from_file_location("check_facts", SCRIPT)
cf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cf)

DECK = """---
theme: none
layout: cover
subtitle: Files on a disk
---

# Files

---
src: ./pages/a.md
---

---
layout: end
---

# Files
"""
PAGES = """---
layout: compare
chapter: Ch 1 · Chapter words
corner: Property
left: Dynamic loading
right: Dynamic linking
reveal: true
clicks: 3
rows:
  - [Method, "first use, then load", `dlopen()` at run time]
  - [Copies, one for all]
---

# Loading and linking

---
layout: figure
clicks: 4
---

# The open() process

<OpenIt :captions="['Look up the name.', 'It\\'s <b>per</b>mitted: a &lt; b.']" class="class-word" :style="{ color: 'style-word' }" />

::note::

Plain <b>markdown</b> with `code <pid>`.

```c {all|2}
int fd = open("grades.txt"); // in a code block
---
```

---
layout: reference
---

# A table

<RevealTable label="spoken only" :rows="[['cell one', 'cell, two']]" />
"""
OPEN = """<script setup>
import Stage from './Stage.vue'
// a comment says: forbidden words, it's not on the slide
defineProps({ captions: Array })
const OUT = ['open("a") = 3', `fd ${n} ready`]   /* another 'hidden' remark */
const NAMES = ['Permission check']
</script>
<template>
  <!-- html remark -->
  <Stage v-slot="{ layer }" :names="NAMES" :out="OUT">
    <div v-if="layer === 'state-word'" v-for="m in ['rw-', 'r--']" :key="'key-word' + m" class="ps-cell">{{ m }} inode 34</div>
  </Stage>
</template>
<style>.css-word { color: red }</style>
"""
STAGE = "<script setup>\ndefineProps({ names: Array, out: Array })\n</script>\n<template><p>Operating system</p></template>\n"
TABLE = "<script setup>\ndefineProps({ label: String, rows: Array })\n</script>\n<template><table :aria-label=\"label\" /></template>\n"
NOTES = "# Notes\n\n## 第 1 張　Files\n\nwelcome\n\n## 第 3 張　The open() process\n\nEACCES when the mode forbids it.\n\n## 第 4 張　A table\n\nlast words\n"
OUTLINE = """# Files

| # | 標題 | 動畫（animated） | 步數 | 版型 |
|---|---|---|---|---|
| 1 | Files | static: cover | 0 | cover |
| 2 | Loading and linking | animated | 3 | compare |
| 3 | The open() process | animated | 4 | figure |
| 4 | A table | static: short | 0 | reference |
| 5 | Files | static: end | 0 | end |

## 過程頁

### 第 3 張　The open() process

- The table is 第 4 張, only mentioned.
"""


def item(say, *words, must=True, kind="check", **more):
    return {"say": say, "kind": kind, "must": must, "any": list(words), **more}


class Case(unittest.TestCase):
    def setUp(self):
        self.repo = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.repo, True)
        self.root = self.repo / "slides"
        for name, text in {"slides/files.md": DECK, "slides/pages/a.md": PAGES, "slides/components/OpenIt.vue": OPEN,
                           "slides/components/Stage.vue": STAGE, "slides/components/RevealTable.vue": TABLE,
                           "NOTES-files.md": NOTES, "OUTLINE-files.md": OUTLINE}.items():
            self.write(name, text)

    def write(self, name, text):
        (self.repo / name).parent.mkdir(parents=True, exist_ok=True)
        (self.repo / name).write_text(text, encoding="utf-8")

    def ledger(self, *items, n=3, title="The open() process"):
        self.write("FACTS-files.json", json.dumps({"slides": [{"n": n, "title": title, "items": list(items)}]}))

    def run_it(self, *args):
        r = subprocess.run([sys.executable, str(SCRIPT), str(self.root), *args], capture_output=True, text=True)
        self.assertNotIn("Traceback", r.stderr)
        return r.returncode, r.stdout + r.stderr


class Words(Case):
    def words(self, n):
        return cf.norm("\n".join(cf.slides(cf.Tree(self.root), "files")[n - 1]["text"]))

    def test_slides(self):
        got = [(s["n"], s["layout"], s["title"]) for s in cf.slides(cf.Tree(self.root), "files")]
        self.assertEqual(got, [(1, "cover", "Files"), (2, "compare", "Loading and linking"), (3, "figure", "The open() process"),
                               (4, "reference", "A table"), (5, "end", "Files")])

    def test_compare_rows(self):
        for want in ("property", "dynamic loading", "dynamic linking", "method", "first use, then load", "dlopen() at run time", "one for all"):
            self.assertIn(want, self.words(2))
        for other in ("chapter words", "compare", "true"):
            self.assertNotIn(other, self.words(2))

    def test_component(self):
        for want in ("look up the name.", "it's permitted: a < b.", "permission check", 'open("a") = 3', "ready", "rw-", "r--", "inode 34",
                     "operating system", "plain markdown with code <pid>.", 'int fd = open("grades.txt"); // in a code block'):
            self.assertIn(want, self.words(3))
        for other in ("forbidden", "hidden", "remark", "class-word", "style-word", "key-word", "state-word", "css-word", "ps-cell", "stage.vue"):
            self.assertNotIn(other, self.words(3))

    def test_attribute_for_screen_readers_only(self):
        self.assertIn("cell, two", self.words(4))
        self.assertNotIn("spoken only", self.words(4))

    def test_printed(self):
        code, out = self.run_it("files", "--text", "--only", "2")
        self.assertEqual(code, 0)
        self.assertIn("## 2 [compare] Loading and linking", out)
        self.assertNotIn("## 3", out)


class Compare(Case):
    def test_covered(self):
        self.ledger(item("permission", "Permission check", "權限"), item("error", "EACCES", kind="failure"))
        code, out = self.run_it()
        self.assertEqual((code, out.splitlines()[-1]), (0, "0 problems"), out)
        self.assertIn("1 only in the NOTES", out)

    def test_missing(self):
        self.ledger(item("permission", "權限", "welcome", "last words"), item("offset", "offset", kind="step"))
        code, out = self.run_it("files")
        self.assertEqual(code, 1)
        self.assertIn("files 3 [check] permission", out)  # notes of other slides do not count
        self.assertIn("files 3 [step] offset", out)
        self.assertEqual(out.splitlines()[-1], "2 problems")

    def test_optional_needs_a_reason(self):
        ok = item("permission", "Permission check")
        self.ledger(ok, item("group", "groups", must=False))
        self.assertIn("must is false without a reason", self.run_it()[1])
        self.ledger(ok, item("group", "groups", must=False, reason="open, see audit"))
        code, out = self.run_it()
        self.assertEqual(code, 0)
        self.assertIn("1 open", out)
        self.ledger(item("group", "groups", must=False, reason="detail"))
        self.assertIn("no item with must: true", self.run_it()[1])

    def test_stale(self):
        for n, title, want in ((3, "Other", 'the deck has "The open() process"'), (9, "Gone", "no such slide"), (2, "The open() process", "now slide 3")):
            with self.subTest(title):
                self.ledger(item("permission", "Permission check"), n=n, title=title)
                code, out = self.run_it()
                self.assertEqual(code, 1)
                self.assertIn(want, out)

    def test_process_slide_without_entry(self):
        self.ledger(item("rows", "one for all"), n=2, title="Loading and linking")
        code, out = self.run_it()
        self.assertEqual(code, 1)
        self.assertIn("files 3: a process slide that the ledger lacks", out)
        self.assertNotIn("files 4: a process", out)
        (self.repo / "FACTS-files.json").unlink()
        self.assertIn("no FACTS-files.json", self.run_it()[1])
        self.write("OUTLINE-files.md", OUTLINE.split("## 過程頁")[0])
        self.assertEqual(self.run_it()[0], 0)
        self.write("OUTLINE-files.md", OUTLINE.split("## 過程頁")[0].replace("The open() process", "open() 的流程"))
        self.assertIn("no FACTS-files.json", self.run_it()[1])

    def test_general_strings(self):
        self.write("slides/pages/a.md", PAGES.replace("# A table", "# A table\n\nshared word").replace("# Loading and linking", "# Loading and linking\n\nshared word"))
        self.ledger(item("permission", "Permission check", "shared word", "open"), item("weak", "3", "ab"))
        code, out = self.run_it()
        self.assertIn('warning: files 3 "shared word" is on 2 of 5 slides', out)
        self.assertNotIn('"Permission check"', out)
        self.assertIn("no usable string", out)
        self.assertEqual(code, 1)

    def test_broken_ledger(self):
        for text in ("{", "[]", '{"slides": [{"n": 3}]}', '{"slides": [{"n": 3, "title": "The open() process", "items": [{"say": "x", "kind": "idea", "must": true, "any": ["xyz"]}]}]}'):
            with self.subTest(text):
                self.write("FACTS-files.json", text)
                self.assertEqual(self.run_it()[0], 1)

    def test_unknown_deck(self):
        self.assertEqual(self.run_it("nothing")[0], 1)
        self.ledger(item("permission", "Permission check"))
        (self.root / "files.md").unlink()
        self.assertEqual(self.run_it()[0], 1)

    def test_revision(self):
        git = lambda *a: subprocess.run(["git", "-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@example.com", *a], check=True, capture_output=True)
        self.write("slides/components/OpenIt.vue", OPEN.replace("Permission check", "Nothing"))
        git("init", "-q"); git("add", "."); git("commit", "-qm", "old")
        self.write("slides/components/OpenIt.vue", OPEN)
        self.ledger(item("permission", "Permission check"))
        self.assertEqual(self.run_it()[0], 0)
        self.assertEqual(self.run_it("--rev", "HEAD")[0], 1)


if __name__ == "__main__":
    unittest.main()
