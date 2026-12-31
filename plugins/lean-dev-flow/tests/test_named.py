#!/usr/bin/env python3
# reads: skills/lean-dev-flow/SKILL.md skills/lean-dev-flow/references skills/lean-dev-flow/templates
"""python3 test_named.py: what the texts of the skill name exists. Apart from test_templates.py, which a change of a text need not run."""
import os, re, unittest

TEMPLATES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills", "lean-dev-flow", "templates")


class Named(unittest.TestCase):
    def test_every_template_the_skill_names_exists(self):
        skill = os.path.dirname(TEMPLATES)
        docs = [os.path.join(skill, "SKILL.md")] + [os.path.join(skill, "references", n)
                                                     for n in sorted(os.listdir(os.path.join(skill, "references"))) if n.endswith(".md")]
        named = set()
        for d in docs:
            with open(d, encoding="utf-8") as f:
                named |= set(re.findall(r"templates/[\w./-]*\w", f.read()))
        self.assertIn("templates/githooks/pre-commit", named)
        for n in sorted(named):     # the skill's templates, or the plugin's own
            self.assertTrue(os.path.exists(os.path.join(skill, n)) or os.path.exists(os.path.join(skill, "..", "..", n)), n)


if __name__ == "__main__":
    unittest.main()
