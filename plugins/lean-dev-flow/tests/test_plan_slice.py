#!/usr/bin/env python3
"""python3 test_plan_slice.py: shared files, groups that share none, and one file per group."""
import os, subprocess, sys, tempfile, unittest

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
        return [line.split(": ", 1)[1] for line in out.splitlines() if line.startswith("group ")]

    def test_shared_files_and_groups(self):
        out, _ = self.run_(PLAN)
        self.assertRegex(out, r"(?m)^  src/fees.ts: Task 2, Task 5$")
        self.assertRegex(out, r"(?m)^  src/index.ts: Task 2, Task 3$")
        self.assertNotIn("money.ts:", out)
        # 2, 3 and 5 share files and fit in one group of 3; 1 and 4 fill the next.
        self.assertEqual(self.groups(out), ["Task 1, Task 4", "Task 2, Task 3, Task 5"])
        self.assertRegex(out, r"(?m)^step 0: none$")

    def test_too_many_together_go_to_step_0(self):
        out, _ = self.run_(PLAN, "--max", "2")
        self.assertRegex(out, r"(?m)^step 0: src/fees.ts, src/index.ts")
        groups = [g.split(", ") for g in self.groups(out)]
        self.assertTrue(all(len(g) <= 2 for g in groups))
        self.assertEqual(sorted(t for g in groups for t in g), ["Task %d" % i for i in range(1, 6)])
        self.assertEqual(groups[0], ["Task 1", "Task 2"])              # in the order of the plan

    def test_out_writes_each_group_with_the_global_part(self):
        out, files = self.run_(PLAN, "--max", "2", "--out", "out")
        names = [n for n in files if n.startswith("group-")]
        self.assertEqual(len(names), len(self.groups(out)))
        for name in names:
            self.assertTrue(files[name].startswith("# Plan\n\nGlobal rules"), name)
            self.assertIn("Keep money as strings.", files[name])
        first = files[names[0]]
        self.assertIn("### Task 1: money", first)
        self.assertIn("Steps for 2.", first)
        self.assertNotIn("### Task 3", first)
        last = next(v for v in files.values() if "### Task 5" in v)
        self.assertNotIn("Not part of task 5", last)
        self.assertIn("src/fees.ts", files["step-0.md"])

    def test_no_tasks(self):
        self.run_("# Plan\n\nnothing\n", want=1)


if __name__ == "__main__":
    unittest.main()
