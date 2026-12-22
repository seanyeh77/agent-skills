#!/usr/bin/env python3
"""python3 test_plan_slice.py: which strings are files, shared files, waves (a change after the create) and one file per group."""
import os, re, subprocess, sys, tempfile, unittest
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
    def run_(self, text, *args, want=0, real=True):
        if real:   # every task ends in a real run, except in the tests about it
            text = re.sub(r"(?m)^(### Task .*)$", r"\1\n- 實跑：`app up` → healthy", text)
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

    def test_a_first_wave_without_a_real_run_is_not_cut(self):
        def plan(first="", second="", head=""):
            return "# Plan\n\n%s\n" % head + self.task(1, "none") + first + "\n" + self.task(2, "none") + "\n" + self.task(3, "Task 1") + second + "\n"
        good = "- 實跑：`docker compose up -d` → prints the address"
        for bad in ("", "- 實跑：", "- 實跑：`app up`", "- 實跑：app up → healthy", "- 實跑：`app up` →\n\nSteps", "Run: `pytest` → ok", "- Run: `pytest` → ok", "```\n- 實跑：`a` → b\n```"):
            out, files = self.run_(plan(bad, good), "--out", "out", want=1, real=False)
            self.assertNotIn("wave 1:", out, bad)
            self.assertEqual(files, {}, bad)
        for ok in (good, "- **實跑**：`a`（空資料夾） → b", "- Real run: `a` -> b"):
            out, _ = self.run_(plan(ok), real=False)
            self.assertIn("waves without a real run (what they add is not proven until a later one): 2\n", out, ok)
        out, _ = self.run_(plan(good, good), real=False)
        self.assertIn("until a later one): none\n", out)
        said = "no line 額度到上限"
        self.assertIn(said, out)
        for no in ("- 額度到上限：繼續／關鍵路徑／等重置", "本計畫的額度到上限：繼續", "```\n額度到上限：繼續\n```"):   # the form, a sentence, an example
            self.assertIn(said, self.run_(plan(good, head=no), real=False)[0], no)
        self.assertNotIn(said, self.run_(plan(good, head="- 額度到上限：繼續（12-22 同意）"), real=False)[0])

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

    def task(self, n, needs=None, path=None):
        return "### Task %d: t\n\n**Files:**\n- Create: `%s`\n%s\n" % (n, path or "src/f%d.ts" % n, "" if needs is None else "- Needs: %s\n" % needs)

    def test_needs_order_the_tasks_and_name_the_longest_chain(self):
        plan = "# Plan\n\n" + self.task(1, "none") + self.task(2, "Task 4（its keys）") + self.task(3, "Task 1") + self.task(4, "Task 1、Task 3") + self.task(5)
        out, _ = self.run_(plan, "--max", "1")
        self.assertEqual(self.waves(out), [["Task 1", "Task 5"], ["Task 3"], ["Task 4"], ["Task 2"]])   # 2 needs a later one
        self.assertIn("longest chain: 4 of 5 tasks: Task 1 > Task 3 > Task 4 > Task 2", out)
        self.assertIn("tasks without Needs: Task 5", out)
        self.assertIn("  group 1: Task 4\n    after: Task 1, Task 3\n", out)

    def test_a_shared_file_does_not_turn_a_need_around(self):
        out, _ = self.run_("# Plan\n\n" + self.task(1, "Task 2", "a.ts") + self.task(2, "none", "a.ts"))
        self.assertEqual(self.waves(out), [["Task 2"], ["Task 1"]])

    def test_needs_that_make_no_sense_stop(self):
        for needs in ("Task 9", "Task 1", "the api", "", "web#1", "none,"):
            self.run_("# Plan\n\n" + self.task(1, needs), want=1)
        self.run_("# Plan\n\n" + self.task(1, "Task 2") + self.task(2, "Task 1"), want=1)

    def test_needs_go_on_in_the_next_lines(self):
        for more in ("Task 1,\n  Task 2", "Task 1\n    Task 2（its keys）"):
            out, _ = self.run_("# Plan\n\n" + self.task(1, "none") + self.task(2, "none") + self.task(3, more))
            self.assertIn("    after: Task 1, Task 2\n", out)
        for more in ("Task 1,\nTask 2", "Task 1\n  - Task 2", "\n  - Task 1\n  - Task 2（its keys）", "Task 1\nTask 2"):
            out, _ = self.run_("# Plan\n\n" + self.task(1, "none") + self.task(2, "none") + self.task(3, more))
            self.assertIn("    after: Task 1, Task 2\n", out, more)
        out, _ = self.run_("# Plan\n\n" + self.task(1, "none") + self.task(2, "Task 1\n- Note: not a need\n**Steps**"))
        self.assertIn("    after: Task 1\n", out)
        self.run_("# Plan\n\n" + self.task(1, "none") + self.task(2, "Task 1\nand the rest"), want=1)

    def uses(self, n, consumes, needs=None):
        return self.task(n, needs) + "**Interfaces:**\n- Consumes: %s\n- Produces: `x%d()`\n\n" % (consumes, n)

    def test_a_task_without_needs_waits_for_what_its_consumes_line_names(self):
        plan = "# Plan\n\n" + self.task(1) + self.task(2) + self.task(3) + self.uses(4, "§3 `Money`；Task 1、3、05 的 `adapt`") \
            + self.uses(5, "Task 2–3 `x`, Task 5 itself") + self.uses(6, "nothing of a task")
        out, _ = self.run_(plan, "--max", "1")
        self.assertEqual(self.waves(out), [["Task 1", "Task 2", "Task 3", "Task 6"], ["Task 4", "Task 5"]])   # 05 is a plan, not Task 5
        self.assertIn("  group 1: Task 4\n    after: Task 1, Task 3\n  group 2: Task 5\n    after: Task 2, Task 3\n", out)
        self.run_("# Plan\n\n" + self.uses(1, "Task 2 `NotifyDeps`") + self.uses(2, "Task 1"), want=1)   # a circle: a person decides
        out, _ = self.run_("# Plan\n\n" + self.uses(1, "Task 2 `NotifyDeps`", "none (Task 2: stand-in)") + self.uses(2, "Task 1"))
        self.assertEqual(self.waves(out), [["Task 1"], ["Task 2"]])
        self.run_("# Plan\n\n" + self.uses(1, "Task 7"), want=1)                       # no such task

    def test_every_circle_is_printed_whole(self):
        plan = "# Plan\n\n" + self.uses(1, "Task 3") + self.uses(2, "Task 1") + self.uses(3, "Task 2") + self.uses(4, "Task 5") + self.uses(5, "Task 4") + self.task(6)
        with tempfile.TemporaryDirectory() as d:
            with open(d + "/plan.md", "w") as f:
                f.write(plan)
            r = subprocess.run([sys.executable, SCRIPT, d + "/plan.md"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("tasks that wait for themselves: Task 1 > Task 2 > Task 3 > Task 1; Task 4 > Task 5 > Task 4\n", r.stderr)

    def test_a_need_left_out_of_the_needs_line_stops(self):
        head = "# Plan\n\n" + self.task(1, "none") + self.task(2, "Task 1") + self.task(3, "none")
        out, _ = self.run_(head + self.uses(4, "Task 2 `a`；Task 3 `b`", "Task 2"), want=1)
        self.assertIn("used (Consumes) but not waited for: Task 4 uses Task 3\n", out)
        self.assertNotIn("wave 1", out)                                                    # nothing is cut
        for needs in ("Task 2, Task 3", "Task 2（Task 3：型別寫在計畫裡，用替身）", "Task 2 (Task 3: stand-in)"):
            out, _ = self.run_(head + self.uses(4, "Task 1；Task 2 `a`；Task 3 `b`", needs))   # Task 1 through Task 2
            self.assertEqual(self.waves(out)[-1], ["Task 4"], needs)
        self.assertEqual(self.waves(out), [["Task 1", "Task 3"], ["Task 2"], ["Task 4"]])     # a stand-in: no wait for Task 3...
        out, _ = self.run_(head + self.uses(4, "Task 3 `b`", "none (Task 3: stand-in)"))
        self.assertIn("Task 4", self.waves(out)[0])                                         # ...so it starts at once

    def test_a_need_that_consumes_does_not_name_is_printed(self):
        head = "# Plan\n\n" + self.task(1, "none") + self.task(2, "none", "src/f1.ts") + self.task(3, "none")
        out, _ = self.run_(head + self.uses(4, "Task 3 `b`", "Task 1, Task 2, Task 3") + self.task(5, "Task 1"))
        self.assertIn("needs that the Consumes line does not name (is each real? a need that is not makes the chain longer): Task 4 > Task 1, Task 4 > Task 2\n", out)
        out, _ = self.run_(head + self.uses(4, "Task 3 `b`", "Task 3") + self.task(5, "Task 1"))   # 5 has no Consumes line: not said
        self.assertIn("does not name (is each real? a need that is not makes the chain longer): none\n", out)

    def test_a_number_may_stand_right_before_the_title(self):
        for mark in ("：標題", "（標題）", ":title", ": title", ""):
            out, _ = self.run_("# Plan\n\n### Task 1%s\n- Create: `a.ts`\n\n### Task 2%s\n- Create: `b.ts`\n" % (mark, mark))
            self.assertEqual(self.waves(out), [["Task 1", "Task 2"]], mark)

    def test_a_number_used_twice_stops(self):
        for a, b in (("1", "1"), ("3.1", "3.2"), ("1", "4a"), ("1", "甲")):
            self.run_("# Plan\n\n### Task %s: x\n- Create: `a.ts`\n\n### Task %s: y\n- Create: `b.ts`\n" % (a, b), want=1)

    def test_several_plans_wait_for_tasks_not_for_whole_plans(self):
        with tempfile.TemporaryDirectory() as d:
            for name, text in (("x-06-api", self.task(1, "none", "api/a.ts") + "- 實跑：`a` → b\n\n" + self.task(2, "Task 1", "api/b.ts")),
                               ("x-07-web", self.task(1, "none", "web/a.ts") + self.task(2, "Task 1, api#2", "web/b.ts"))):
                with open("%s/%s.md" % (d, name), "w") as f:
                    f.write("# %s\n\n%s%s" % (name, "額度到上限：繼續\n\n" if "web" in name else "", text))
            args = [sys.executable, SCRIPT, d + "/x-06-api.md", d + "/x-07-web.md"]
            r = subprocess.run([*args, "--out", d + "/out"], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("no line 額度到上限", r.stdout)                                   # one of the two plans has none
            self.assertEqual(self.waves(r.stdout), [["06-api#1", "07-web#1"], ["06-api#2"], ["07-web#2"]])
            self.assertEqual(self.groups(r.stdout)[:2], ["06-api#1", "07-web#1"])       # one agent, one plan
            with open(d + "/out/wave-1-group-2.md") as f:
                self.assertTrue(f.read().startswith("# x-07-web"))
            with open(d + "/x-07-web.md", "a") as f:
                f.write(self.task(3, "x#1", "web/c.ts"))                                 # x is in both names
            self.assertEqual(subprocess.run(args, capture_output=True).returncode, 1)


if __name__ == "__main__":
    unittest.main()
