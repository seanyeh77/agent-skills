#!/usr/bin/env python3
# reads: scripts/sync_shared.py
import contextlib, io, pathlib, sys, tempfile, unittest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import sync_shared


class Sync(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = pathlib.Path(d.name)
        self.skill = self.root / "plugins/p/skills/a/SKILL.md"
        self.skill.parent.mkdir(parents=True)
        (self.root / "plugins/p/shared").mkdir()
        (self.root / "plugins/p/shared/x.md").write_text("new \\1 text\n")
        self.skill.write_text("top\n<!-- shared:x -->\nold\n<!-- /shared:x -->\nend\n")

    def run_it(self, check):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return sync_shared.main(check, self.root)

    def test_check_reports_and_changes_nothing(self):
        before = self.skill.read_text()
        self.assertEqual(self.run_it(True), 1)
        self.assertEqual(self.skill.read_text(), before)

    def test_write_then_check(self):
        self.assertEqual(self.run_it(False), 0)
        self.assertEqual(self.skill.read_text(), "top\n<!-- shared:x -->\nnew \\1 text\n<!-- /shared:x -->\nend\n")
        self.assertEqual(self.run_it(True), 0)

    def test_agents_take_it_too(self):
        agent = self.root / "plugins/p/agents/b.md"
        agent.parent.mkdir()
        agent.write_text("---\nname: b\n---\n<!-- shared:x -->\n<!-- /shared:x -->\n")
        self.assertEqual(self.run_it(False), 0)
        self.assertIn("new \\1 text", agent.read_text())
        self.assertEqual(self.run_it(True), 0)

    def test_missing_source_and_missing_partner(self):
        self.skill.write_text("<!-- shared:x -->\n<!-- /shared:x -->\n<!-- shared:y -->\n<!-- /shared:y -->\n")
        self.assertEqual(self.run_it(True), 1)
        self.skill.write_text("<!-- shared:x -->\nnew\n")
        self.assertEqual(self.run_it(False), 1)


if __name__ == "__main__":
    unittest.main()
