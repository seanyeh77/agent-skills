#!/usr/bin/env python3
"""python3 test_scratch.py: where scratch.py puts the temporary files, and what it deletes."""
import importlib.util, json, os, shutil, stat, sys, tempfile, time, unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("scratch", Path(__file__).with_name("scratch.py"))
s = importlib.util.module_from_spec(spec)
spec.loader.exec_module(s)
IDS = ["%08x-0000-4000-8000-000000000000" % i for i in range(6)]


class Scratch(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.root, self.conf, self.file = self.dir / "scratch", self.dir / "conf", self.dir / "conf" / "settings.json"
        self.conf.mkdir()

    def test_in_memory_takes_the_innermost_mount(self):
        m = self.dir / "mounts"
        m.write_text("/dev/sda / ext4 rw 0 0\ntmpfs /tmp tmpfs rw 0 0\n/dev/sdb /tmp/disk ext4 rw 0 0\ntmpfs /a\\040b tmpfs rw 0 0\n")
        for path, want in (("/tmp", True), ("/tmp/x", True), ("/tmpfile", False), ("/tmp/disk/x", False), ("/usr/x", False), ("/a b/c", True)):
            self.assertEqual(s.in_memory(path, str(m)), want, path)

    def test_the_setting_is_added_and_the_rest_kept(self):
        real = self.dir / "dotfiles.json"
        real.write_text('{"model": "字", "env": {"A": "1"}}')
        real.chmod(0o600)
        self.file.symlink_to(real)
        with mock.patch.object(s, "FREE", 0):
            s.move(self.file, str(self.root))
        self.assertEqual(json.loads(real.read_text()), {"model": "字", "env": {"A": "1", "CLAUDE_CODE_TMPDIR": str(self.root)}})
        self.assertTrue(self.file.is_symlink())
        self.assertEqual((stat.S_IMODE(real.stat().st_mode), stat.S_IMODE(self.root.stat().st_mode)), (0o600, 0o700))
        self.assertEqual([p.name for p in self.dir.glob("*.tmp")], [])

    def test_no_settings_file_yet(self):
        with mock.patch.object(s, "FREE", 0):
            s.move(self.file, str(self.root))
        self.assertIn("CLAUDE_CODE_TMPDIR", json.loads(self.file.read_text())["env"])

    def test_the_file_is_left_alone(self):
        for text, free in (('{"env": {"CLAUDE_CODE_TMPDIR": "/x"}}', 0), ("{broken", 0), ("[]", 0), ("{}", 1 << 80)):
            with self.subTest(text), mock.patch.object(s, "FREE", free):
                self.file.write_text(text)
                try:
                    s.move(self.file, str(self.root))
                except Exception:
                    pass        # main() swallows it
                self.assertEqual(self.file.read_text(), text)

    def test_main(self):
        home = {"HOME": str(self.dir), "CLAUDE_CONFIG_DIR": str(self.conf)}
        for extra, memory, want in (({}, ["/tmp"], True), ({}, [], False), ({}, ["/tmp", str(self.dir)], False),
                                    ({"AGENT_SKILLS_SCRATCH": "off"}, ["/tmp"], False), ({"CLAUDE_CODE_TMPDIR": "/x"}, ["/tmp"], False)):
            with self.subTest(extra=extra, memory=memory), mock.patch.dict(os.environ, {**home, **extra}, clear=True), \
                    mock.patch.object(s, "in_memory", lambda p: any(p.startswith(m) for m in memory) if p == "/tmp" else str(self.dir) in memory), \
                    mock.patch.object(s, "FREE", 0), mock.patch.object(sys, "platform", "linux"), mock.patch.object(sys, "stdin", __import__("io").StringIO("{}")):
                self.file.unlink(missing_ok=True)
                s.main()
                self.assertEqual(self.file.exists(), want)

    def test_only_old_sessions_are_deleted(self):
        now = time.time()
        elsewhere = self.dir / "elsewhere" / IDS[5]
        elsewhere.mkdir(parents=True)
        os.utime(elsewhere, (0, 0))
        project = self.root / "claude-1000" / "-p"
        outside = self.dir / "outside"
        outside.mkdir()
        (outside / "keep").write_text("")
        old, busy, talking, current, linked = IDS[:5]
        for name in (old, busy, talking, current, "not-a-session"):
            (project / name / "sub").mkdir(parents=True)
            (project / name / "sub" / "f").write_text("")
        (project / old / "link").symlink_to(outside)
        (project / linked).symlink_to(outside)
        (self.root / "claude-1000" / "-linked").symlink_to(elsewhere.parent)
        (self.conf / "projects" / "-p").mkdir(parents=True)
        (self.conf / "projects" / "-p" / f"{talking}.jsonl").write_text("")
        for at, dirs, files in os.walk(self.root, topdown=False):
            for n in dirs + files:
                os.utime(os.path.join(at, n), (now - 8 * 86400,) * 2, follow_symlinks=False)
        os.utime(project / busy / "sub" / "f")
        s.clean(str(self.root), str(self.conf), current, now)
        self.assertEqual({p.name for p in project.iterdir()}, {busy, talking, current, linked, "not-a-session"})
        self.assertTrue((outside / "keep").exists() and elsewhere.exists())
        shutil.copytree(project / "not-a-session", project / old)       # again the same day: nothing
        os.utime(project / old, (0, 0))
        s.clean(str(self.root), str(self.conf), None, now + 60)
        self.assertTrue((project / old).exists())


if __name__ == "__main__":
    unittest.main()
