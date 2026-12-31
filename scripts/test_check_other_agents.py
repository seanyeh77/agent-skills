#!/usr/bin/env python3
# reads: scripts/check_other_agents.py
"""python3 test_check_other_agents.py: mistakes planted in a copy of what check_other_agents.py reads."""
import json, os, pathlib, shutil, sys, tempfile, unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import check_other_agents as c  # noqa: E402


class OtherAgents(unittest.TestCase):
    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.root)
        for name in (".claude-plugin", ".agents/plugins", "plugins/a/skills/s"):
            (self.root / name).mkdir(parents=True)
        self.lists(["a", "all"], ["a"])
        (self.root / "CLAUDE.md").write_text("x")
        os.symlink("CLAUDE.md", self.root / "AGENTS.md")
        self.skill("description: Use when x")

    def lists(self, claude, codex, path="./plugins/%s", kind="local", codex_name="m"):
        write = lambda name, plugins: (self.root / name).write_text(json.dumps({"name": codex_name if "agents" in name else "m", "plugins": plugins}))
        write(".claude-plugin/marketplace.json", [{"name": n, "source": "./plugins/" + n} for n in claude])
        write(".agents/plugins/marketplace.json", [{"name": n, "source": {"source": kind, "path": path % n}} for n in codex])

    def skill(self, line):
        (self.root / "plugins/a/skills/s/SKILL.md").write_text("---\nname: s\n%s\n---\n# S: a # b\n" % line, encoding="utf-8")

    def said(self):
        return "\n".join(c.problems(self.root))

    def test_good(self):
        for line in ("description: Use when x", 'description: "Use: when # x"', 'description: "say \\"x\\": y"', "description: a:b, c#d", 'description: "%s"' % ("x" * 1024)):
            self.skill(line)
            self.assertEqual(self.said(), "", line)

    def test_frontmatter_that_another_tool_may_read_otherwise(self):
        for line in ("description: Use: x", "description: x # y", "description: x:", "description: 'x: y'", "description: [x]", "description: a:\tb", "description: null", "description: 12", 'description: "x" y: z'):
            self.skill(line)
            self.assertIn("put the description in double quotes", self.said(), line)
        for line in ("description: a\n  b: c", "description: |\n  x", "description:", "description: x\n\tb"):
            self.skill(line)
            self.assertIn('not "key: value" on one line', self.said(), line)
        for line, size in (("description: " + "x" * 1025, 1025), ('description: ""', 0), ("other: x", 0)):
            self.skill(line)
            self.assertIn("the description has %d characters" % size, self.said())
        for line, why in (("description: x\ndescription: y", "twice"), ('description: "a\\qb"', "has a \\")):
            self.skill(line)
            self.assertIn(why, self.said(), line)
        for text in ("---\nname: s\ndescription: x\n", "# S\n", ""):
            (self.root / "plugins/a/skills/s/SKILL.md").write_text(text)
            self.assertIn("no frontmatter", self.said(), text)

    def test_the_two_lists(self):
        for claude, codex, name in ((["a", "b"], ["a"], "b"), (["a"], ["a", "b"], "b"), (["a", "all"], ["a", "all"], "all"), (["a"], ["a", "a"], "a")):
            self.lists(claude, codex)
            self.assertIn(name + ": not the same", self.said())
        for other in ({"path": "./other/%s"}, {"kind": "url"}):
            self.lists(["a"], ["a"], **other)
            self.assertIn("a: not the same", self.said())
        self.lists(["a"], ["a"], codex_name="n")
        self.assertIn("different names", self.said())

    def test_agents_md_is_the_same_file(self):
        (self.root / "AGENTS.md").unlink()
        self.assertIn("AGENTS.md", self.said())
        (self.root / "AGENTS.md").write_text("x")
        self.assertIn("AGENTS.md", self.said())


if __name__ == "__main__":
    unittest.main()
