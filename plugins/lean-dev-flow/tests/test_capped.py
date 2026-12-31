#!/usr/bin/env python3
# reads: skills/lean-dev-flow/templates/scripts/capped.sh
"""python3 test_capped.py: templates/scripts/capped.sh with the real systemd, in a slice of its own that is removed at the end.
Without a systemd of the user that can limit memory (it needs cgroup v2) only the way without a limit is tested."""
import os, shutil, signal, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
CAPPED = os.path.join(HERE, "..", "skills", "lean-dev-flow", "templates", "scripts", "capped.sh")
SLICE = "devcappedsh%d.slice" % os.getpid()
NOTICE = "no limit on memory"
HAS_SYSTEMD = os.path.exists("/sys/fs/cgroup/cgroup.controllers") and shutil.which("systemd-run") is not None and subprocess.run(
    ["systemd-run", "--user", "--scope", "-q", "--", "true"], capture_output=True).returncode == 0
needs_systemd = unittest.skipUnless(HAS_SYSTEMD, "no systemd of the user that can limit memory")
EAT = [sys.executable, "-c", "b = bytearray(b'x') * (200 << 20); print('ate', len(b) >> 20)"]   # written, not only reserved


def tearDownModule():
    if HAS_SYSTEMD:
        for what in ("stop", "revert"):
            subprocess.run(["systemctl", "--user", what, SLICE], capture_output=True)


class Capped(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        os.mkdir(self.dir + "/scripts")
        self.script = shutil.copy(CAPPED, self.dir + "/scripts")
        self.memory("1G")

    def memory(self, text):
        with open(self.dir + "/dev.json", "w") as f:
            f.write('{"tests": [{"name": "memory", "run": "x"}], "memory": "%s", "jobs": 2}' % text if text else "{}")

    def run_it(self, *cmd, before=(), **env):
        return subprocess.run([*before, "/bin/sh", self.script, *cmd], capture_output=True, text=True, timeout=60, cwd="/",
                              env={**os.environ, "CAPPED_SLICE": SLICE, **env})

    def limit(self):
        with open("/proc/meminfo") as f:
            total = int(f.readline().split()[1]) * 1024
        r = subprocess.run(["systemctl", "--user", "show", SLICE, "-p", "MemoryMax", "-p", "MemorySwapMax"], capture_output=True, text=True)
        d = dict(line.split("=") for line in r.stdout.split())
        return int(d["MemoryMax"]), int(d["MemorySwapMax"]), total

    @needs_systemd
    def test_the_limit_comes_from_dev_json(self):
        self.assertEqual(self.run_it("true").stderr, "")
        self.assertEqual(self.limit()[:2], (1 << 30, 0))
        for text in ("50%", ""):
            self.memory("2G")
            self.run_it("true")
            self.memory(text)
            self.assertEqual(self.run_it("true").stderr, "")
            got, _, total = self.limit()
            self.assertAlmostEqual(got / total, 0.5, places=2, msg=text)
        os.remove(self.dir + "/dev.json")
        self.assertEqual((self.run_it("true").returncode, self.run_it("true").stderr), (0, ""))

    @needs_systemd
    def test_a_limit_written_wrong_is_said_and_never_reaches_the_slice(self):
        for text in ('"8"', '"100K"', '"6GB"', '"6g"', '"200%"', '"0"', '"0%"', '"infinity"', '""', "6000000000", "null"):
            with open(self.dir + "/dev.json", "w") as f:
                f.write('{"jobs": 2, "memory": %s}' % text)
            r = self.run_it("echo", "ran")
            self.assertEqual((r.stdout, text in r.stderr, "using 50%" in r.stderr, NOTICE in r.stderr), ("ran\n", True, True, False), r.stderr)
            got, _, total = self.limit()
            self.assertAlmostEqual(got / total, 0.5, places=2, msg=text)
        with open(self.dir + "/dev.json", "w") as f:
            f.write('{"memory"\t:\t"300M"}')
        self.assertEqual((self.run_it("true").stderr, self.limit()[0]), ("", 300 << 20))

    @needs_systemd
    def test_a_slice_without_a_limit_is_noticed(self):
        self.addCleanup(subprocess.run, ["systemctl", "--user", "stop", "nolimit" + SLICE], capture_output=True)
        with tempfile.TemporaryDirectory() as d:
            with open(d + "/systemctl", "w") as f:
                f.write("#!/bin/sh\nexit 0\n")               # says it set the limit and did not
            os.chmod(d + "/systemctl", 0o755)
            r = self.run_it("echo", "ran", PATH=d + ":" + os.environ["PATH"], CAPPED_SLICE="nolimit" + SLICE)
        self.assertEqual((r.returncode, r.stdout), (0, "ran\n"))
        self.assertIn(NOTICE, r.stderr)

    @needs_systemd
    def test_over_the_limit_only_the_inside_dies(self):
        outer = ["/bin/sh", "-c", '"$@"; echo "outside rc=$?"', "outer"]
        self.memory("64M")
        self.assertRegex(self.run_it(*EAT, before=outer).stdout, r"^outside rc=(137|143)\n$")
        self.memory("1G")
        self.assertEqual(self.run_it(*EAT, before=outer).stdout, "ate 200\noutside rc=0\n")

    @needs_systemd
    def test_the_rest_goes_on_whatever_the_default_of_systemd_is(self):
        seen = 'systemctl --user show "$(basename "$(cut -d: -f3 /proc/self/cgroup)")" -p OOMPolicy'
        known = subprocess.run(["systemd-run", "--user", "--scope", "-q", "-p", "OOMPolicy=continue", "--", "true"], capture_output=True).returncode == 0
        if known:
            self.assertEqual(self.run_it("/bin/sh", "-c", seen).stdout, "OOMPolicy=continue\n")
        with tempfile.TemporaryDirectory() as d:                             # a systemd before 253: the limit stays
            with open(d + "/systemd-run", "w") as f:
                f.write('#!/bin/sh\ncase "$*" in *OOMPolicy*) exit 1 ;; esac\nexec %s "$@"\n' % shutil.which("systemd-run"))
            os.chmod(d + "/systemd-run", 0o755)
            r = self.run_it("cat", "/proc/self/cgroup", PATH=d + ":" + os.environ["PATH"])
        self.assertEqual((r.returncode, r.stderr, r.stdout.count(SLICE)), (0, "", 1))

    @needs_systemd
    def test_two_at_once_share_one_limit(self):
        self.memory("300M")
        self.assertEqual(self.run_it(*EAT).returncode, 0)
        hold = EAT[:2] + ["import sys; b = bytearray(b'x') * (200 << 20); print('ready', flush=True); sys.stdin.read()"]
        with subprocess.Popen(["/bin/sh", self.script, *hold], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                              env={**os.environ, "CAPPED_SLICE": SLICE}) as first:
            self.assertEqual(first.stdout.readline(), "ready\n")
            second = self.run_it(*EAT)
            first.stdin.close()
            self.assertTrue(second.returncode or first.wait(30))          # the kernel chooses which one

    @needs_systemd
    def test_inside_it_and_also_when_nested(self):
        for before in ([], ["/bin/sh", self.script]):
            r = self.run_it(*before, "cat", "/proc/self/cgroup")
            self.assertEqual((r.returncode, r.stdout.count(SLICE)), (0, 1), r.stdout + r.stderr)
        self.assertEqual(self.run_it("cat", "/proc/self/oom_score_adj").stdout, "1000\n")    # also the first to go when the computer has none left
        self.assertEqual(self.run_it("printenv", "DBUS_SESSION_BUS_ADDRESS").stdout, "disabled:\n")

    def test_exit_code_and_arguments_pass_through(self):
        self.assertEqual(self.run_it("/bin/sh", "-c", "exit 7").returncode, 7)
        self.assertEqual(self.run_it("printf", "[%s]", "a b", "", "$HOME").stdout, "[a b][][$HOME]")
        self.assertEqual(self.run_it().returncode, 2)

    def test_an_interrupt_reaches_the_command(self):
        with subprocess.Popen(["/bin/sh", self.script, "/bin/sh", "-c", "trap 'echo got it; exit 9' INT; echo begun; while :; do sleep 0.1; done"],
                              stdout=subprocess.PIPE, text=True, env={**os.environ, "CAPPED_SLICE": SLICE}, start_new_session=True,
                              preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL)) as p:   # a test in the background would pass on that it is ignored
            self.addCleanup(lambda: p.poll() is None and os.killpg(p.pid, signal.SIGKILL))
            self.assertEqual(p.stdout.readline(), "begun\n")
            os.killpg(p.pid, signal.SIGINT)
            self.assertEqual((p.communicate(timeout=30)[0], p.returncode), ("got it\n", 9))

    def test_without_a_limit_it_says_so_and_runs(self):
        fail, ok = "#!/bin/sh\nexit 1\n", "#!/bin/sh\nexit 0\n"
        for files in ({}, {"systemctl": fail, "systemd-run": fail}, {"systemctl": ok, "systemd-run": fail}, {"systemctl": ok}):
            with self.subTest(files), tempfile.TemporaryDirectory() as d:
                for name in ("sed", "head", "dirname", "cat", "grep"):
                    os.symlink(shutil.which(name), os.path.join(d, name))
                for name, body in files.items():
                    with open(os.path.join(d, name), "w") as f:
                        f.write(body)
                    os.chmod(os.path.join(d, name), 0o755)
                r = self.run_it("/bin/sh", "-c", "echo ran; exit 3", PATH=d)
                self.assertEqual((r.returncode, r.stdout, r.stderr.count("\n")), (3, "ran\n", 1), r.stderr)
                self.assertIn(NOTICE, r.stderr)


if __name__ == "__main__":
    unittest.main()
