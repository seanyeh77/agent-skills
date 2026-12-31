"""The list of released templates only grows. Apart from test_terminal.py, which runs in a copy without git."""
import subprocess, unittest
from pathlib import Path

SKILL = Path(__file__).parents[1] / "skills/bash-terminal-progress-ui"


class Versions(unittest.TestCase):
    def test_released_versions_stay(self):
        """a line that was published says which version an old copy is: add lines, never change one"""
        name = "templates/versions"
        old = subprocess.run(["git", "show", "origin/main:./" + name], cwd=SKILL, capture_output=True, text=True)
        if old.returncode:
            self.skipTest("nothing published to compare with")
        now = (SKILL / name).read_text().splitlines()
        self.assertEqual(now[:len(old.stdout.splitlines())], old.stdout.splitlines())


if __name__ == "__main__":
    unittest.main()
