#!/usr/bin/env python3
"""python3 test_plan_slice.py: which strings are files, shared files, waves (a change after the create) and one file per group."""
import os, subprocess, sys, tempfile, unittest
os.environ["LEAN_DEV_FLOW_LOG"] = "off"   # the hooks run by these tests do not count as real use

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills", "lean-dev-flow", "scripts", "plan_slice.py")

PLAN = """# Plan

Global rules that every slice needs.

## Architecture

Keep money as strings.

### Task 1: money

**Files:**
- Create: `src/money.ts`
- Test: `test/money.test.ts`

Steps for 1.

### Task 2: fees

**Files:**
- Modify: `src/fees.ts:10-40`
- Modify: `src/index.ts`

Steps for 2.

### Task 3: report

**Files:**
- Create: `src/report.ts`
- Modify: `src/index.ts`

### Task 4: alone

**Files:**
- Create: `src/alone.ts`

### Task 5: tax

**Files:**
- Modify: `src/fees.ts`
- Test: `test/tax.test.ts`

## After the tasks

Not part of task 5.
"""

# Task 2 changes what Task 1 creates; Task 3 and Task 4 share nothing.
RELAY = """# Plan

### Task 1: core

**Files:**
- Create: `lib/core.ts`

### Task 2: on top

**Files:**
- Modify: `lib/core.ts`（add the loop）

### Task 3: other

**Files:**
- Create: `lib/other.ts`

### Task 4: last

**Files:**
- Create: `lib/last.ts`
"""

# The ways a real plan wrote its Files lines: short paths after a full one, {a,b}, notes in brackets, names that are not
# files. Seven files are really shared.
SHORT = """# Plan

### Task 1: kit

**Files:**
- Create: `packages/kit/package.json`（`exports`: `.`、`./manifest`）、`tsconfig.json`
- Create: `packages/kit/src/types.ts`（only re-exports）、`src/manifest.ts`、`src/index.ts`
- Create: `packages/common/src/limits.ts`（hosts first; Task 8 adds `LIMIT_HOSTS`）
- Test: `packages/kit/test/manifest.test.ts`、`test/errors.test.ts`

### Task 2: hub

**Files:**
- Create: `packages/plugins/hub/package.json`（`@x/hub`, `exports`: `.`、`./list`）、`src/index.ts`、`src/list.ts`
- Modify: `apps/runner/src/main.ts`（call `setup` after start）
- Test: `packages/plugins/hub/test/hub.test.ts`

### Task 3: more hub

**Files:**
- Create: `packages/plugins/hub/src/extra.ts`
- Modify: `packages/plugins/hub/src/list.ts`

### Task 4: log

**Files:**
- Create: `apps/log/src/log.ts`、`apps/runner/src/ingest.ts`
- Modify: `apps/runner/src/main.ts`（start it; dir `RUN_SLOW=1`）
- Test: `apps/runner/test/ingest.test.ts`、`ingest-restart.test.ts`

### Task 5: alpha upstream

**Files:**
- Create: `packages/plugins/alpha/src/upstream/{api,protocol}.ts`
- Test: `packages/plugins/alpha/test/parse.test.ts`、`test/fixtures/*.json`

### Task 6: alpha flow

**Files:**
- Create: `packages/plugins/alpha/src/flow.ts`、`src/manifest.ts`、`src/index.ts`
- Modify: `packages/plugins/alpha/src/upstream/api.ts`（`sync` calls `collect(a, b)`）
- Modify: `packages/plugins/hub/src/{index,list}.ts`（add alpha）

### Task 7: alpha login

**Files:**
- Create: `packages/plugins/alpha/src/login.ts`
- Modify: `packages/plugins/alpha/src/index.ts`（`Plugin.run`）

### Task 8: limits

**Files:**
- Modify: `packages/common/src/limits.ts`

### Task 9: e2e

**Files:**
- Create: `tests/e2e/compose.yaml`（only `a` and `b`; network `inner`（internal, `10.0.0.0/24`）and `outer`）、`tests/e2e/probe/{Dockerfile,probe.mjs}`

### Task 10: e2e sync

**Files:**
- Modify: `tests/e2e/compose.yaml`（add `db`）
- Create: `tests/e2e/driver/{Dockerfile,driver.ts}`、`tests/e2e/sync.test.ts`
"""


class Slice(unittest.TestCase):
    def run_(self, text, *args, want=0):
        with tempfile.TemporaryDirectory() as d:
            with open(d + "/plan.md", "w") as f:
                f.write(text)
            r = subprocess.run([sys.executable, SCRIPT, d + "/plan.md", *args], cwd=d, capture_output=True, text=True)
            self.assertEqual(r.returncode, want, r.stdout + r.stderr)
            files = {}
            for name in sorted(os.listdir(d + "/out")) if os.path.isdir(d + "/out") else []:
                with open(d + "/out/" + name) as f:
                    files[name] = f.read()
            return r.stdout, files

    def groups(self, out):
        return [line.split(": ", 1)[1] for line in out.splitlines() if line.startswith("  group ")]

    def test_shared_files_and_waves(self):
        out, _ = self.run_(PLAN)
        self.assertRegex(out, r"(?m)^  src/fees.ts: Task 2 \(modify\), Task 5 \(modify\)$")
        self.assertRegex(out, r"(?m)^  src/index.ts: Task 2 \(modify\), Task 3 \(modify\)$")
        self.assertNotIn("money.ts:", out)
        # 3 and 5 change what 2 changes, so they wait for it; tasks in one wave share no file.
        self.assertEqual(self.waves(out), [["Task 1", "Task 2", "Task 4"], ["Task 3", "Task 5"]])
        self.assertEqual(self.groups(out), ["Task 1, Task 2, Task 4", "Task 3, Task 5"])

    def test_max_splits_a_wave_into_groups(self):
        out, _ = self.run_(PLAN, "--max", "2")
        self.assertEqual(self.groups(out), ["Task 1, Task 2", "Task 4", "Task 3, Task 5"])

    def test_out_writes_each_group_with_the_global_part(self):
        out, files = self.run_(PLAN, "--max", "2", "--out", "out")
        self.assertEqual(sorted(files), ["wave-1-group-1.md", "wave-1-group-2.md", "wave-2-group-1.md"])
        for name, text in files.items():
            self.assertTrue(text.startswith("# Plan\n\nGlobal rules"), name)
            self.assertIn("Keep money as strings.", text)
        first = files["wave-1-group-1.md"]
        self.assertIn("### Task 1: money", first)
        self.assertIn("Steps for 2.", first)
        self.assertNotIn("### Task 3", first)
        last = files["wave-2-group-1.md"]
        self.assertIn("### Task 5", last)
        self.assertNotIn("Not part of task 5", last)

    def test_no_tasks(self):
        self.run_("# Plan\n\nnothing\n", want=1)

    def waves(self, out):
        return [line.split(": ", 1)[1].split(", ") for line in out.splitlines() if line.startswith("wave ")]

    def shared(self, out):
        lines = out.split("files changed by two or more tasks:", 1)[1].split("\n")[1:]
        lines = lines[:next((i for i, l in enumerate(lines) if not l.startswith("  ")), len(lines))]
        return {l.split(": ")[0].strip(): l.split(": ", 1)[1] for l in lines}

    def test_waves_put_a_change_after_the_create(self):
        out, _ = self.run_(RELAY)
        self.assertEqual(self.waves(out), [["Task 1", "Task 3", "Task 4"], ["Task 2"]])
        self.assertEqual(self.shared(out)["lib/core.ts"], "Task 1 (create), Task 2 (modify)")

    def test_paths_written_the_short_way(self):
        out, _ = self.run_(SHORT)
        shared = self.shared(out)
        self.assertEqual(sorted(shared), ["apps/runner/src/main.ts", "packages/common/src/limits.ts",
                                          "packages/plugins/alpha/src/index.ts", "packages/plugins/alpha/src/upstream/api.ts",
                                          "packages/plugins/hub/src/index.ts", "packages/plugins/hub/src/list.ts",
                                          "tests/e2e/compose.yaml"])
        for p in ("src/index.ts", "src/manifest.ts", ".", "exports", "LIMIT_HOSTS", "RUN_SLOW=1", "./list", "Plugin.run",
                  "packages/kit/src/manifest.ts"):
            self.assertNotIn(p, shared)
        self.assertEqual(shared["packages/plugins/hub/src/list.ts"], "Task 2 (create), Task 3 (modify), Task 6 (modify)")
        waves = self.waves(out)
        at = {t: n for n, w in enumerate(waves) for t in w}
        self.assertLess(at["Task 3"], at["Task 6"])
        self.assertLess(at["Task 5"], at["Task 6"])
        self.assertLess(at["Task 6"], at["Task 7"])
        self.assertLess(at["Task 2"], at["Task 4"])           # both change main.ts: never in the same wave
        self.assertLess(at["Task 1"], at["Task 8"])           # Task 1 creates the shared limits file
        self.assertLess(at["Task 9"], at["Task 10"])
        self.assertIn("tasks without Files: none", out)

    def test_a_folder_waits_for_the_files_in_it(self):
        out, _ = self.run_(RELAY + "\n### Task 5: snapshot\n\n**Files:**\n- Modify: `lib` snapshot of the tests\n")
        self.assertEqual(self.waves(out)[-1], ["Task 5"])
        self.assertNotIn("  lib:", out)

    def test_tasks_without_files_are_named_and_wait(self):
        out, _ = self.run_(RELAY.replace("**Files:**\n- Create: `lib/other.ts`\n", "No list.\n"))
        self.assertIn("tasks without Files: Task 3", out)
        waves = self.waves(out)
        self.assertEqual(waves[[i for i, w in enumerate(waves) if "Task 3" in w][0]], ["Task 3"])
        self.assertEqual(waves[-1], ["Task 4"])


if __name__ == "__main__":
    unittest.main()
