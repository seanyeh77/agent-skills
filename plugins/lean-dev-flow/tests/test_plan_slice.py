#!/usr/bin/env python3
# reads: skills/lean-dev-flow/scripts/plan_slice.py
"""python3 test_plan_slice.py: which strings are files, shared files, the list of groups (what waits for each other together) and one file per group."""
import importlib.util, os, random, re, subprocess, sys, tempfile, unittest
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
        return [m[1] for m in re.finditer(r"(?m)^ ?\d+\. (.*?)(?:  \[.*)?$", out)]

    def test_what_waits_for_each_other_is_one_group_and_nothing_else(self):
        out, _ = self.run_(PLAN)
        self.assertRegex(out, r"(?m)^  src/fees.ts: Task 2 \(modify\), Task 5 \(modify\)$")
        self.assertRegex(out, r"(?m)^  src/index.ts: Task 2 \(modify\), Task 3 \(modify\)$")
        self.assertNotIn("money.ts:", out)
        self.assertEqual(self.groups(out), ["Task 2, Task 3, Task 5", "Task 1", "Task 4"])   # 3 and 5 change what 2 changes; most hangs on 2
        self.assertEqual(out.count("[now]"), 3)

    def test_max_ends_a_group(self):
        out, _ = self.run_(PLAN, "--max", "2")
        self.assertEqual(self.groups(out), ["Task 2, Task 3", "Task 1", "Task 4", "Task 5"])
        self.assertIn(" 4. Task 5\n    after: Task 2\n", out)

    def test_out_writes_each_group_with_the_global_part(self):
        out, files = self.run_(PLAN, "--max", "2", "--out", "out")
        self.assertEqual(sorted(files), ["01-task-2-3.md", "02-task-1.md", "03-task-4.md", "04-task-5.md"])
        for name, text in files.items():
            self.assertTrue(text.startswith("# Plan\n\nGlobal rules"), name)
            self.assertIn("Keep money as strings.", text)
        self.assertIn("### Task 3: report", files["01-task-2-3.md"])
        self.assertIn("Steps for 2.", files["01-task-2-3.md"])
        self.assertNotIn("### Task 1", files["01-task-2-3.md"])
        self.assertIn("### Task 5", files["04-task-5.md"])
        self.assertNotIn("Not part of task 5", files["04-task-5.md"])

    def chain(self, *needs, head=(), more={}, files={}):
        """a plan: Task N needs NEEDS[N - 1]; HEAD lines before the first task, MORE {n: a line in task n}, FILES {n: its path}"""
        return "# Plan\n\n%s\n\n" % "\n".join(head) + "".join(self.task(n, w, files.get(n)) + more.get(n, "") + "\n\n" for n, w in enumerate(needs, 1))

    def test_what_the_user_wants_first_stands_first_with_all_it_needs(self):
        needs = ("none", "none", "Task 2", "Task 3", "Task 1", "none")
        self.assertEqual(self.groups(self.run_(self.chain(*needs))[0]), ["Task 2, Task 3, Task 4", "Task 1, Task 5", "Task 6"])
        out, _ = self.run_(self.chain(*needs, head=["- **第一版**：Task 5、6"]))
        self.assertEqual(self.groups(out), ["Task 1, Task 5", "Task 6", "Task 2, Task 3, Task 4"])          # 1 too: 5 needs it
        self.assertEqual(out.count("[first version]"), 2)
        out, _ = self.run_(self.chain("none", "Task 1", "Task 2", head=["第一版：Task 2"]))
        self.assertEqual(self.groups(out), ["Task 1, Task 2", "Task 3"])                                     # never mixed with the rest
        out, _ = self.run_(self.chain("none", "Task 1", "Task 2", "none", head=["```", "第一版：Task 4", "```"]))
        self.assertEqual(self.groups(out)[0], "Task 1, Task 2, Task 3")                                      # an example

    def test_one_usable_thing_after_the_other(self):
        needs, files = ("none", "none", "Task 1, Task 2", "none", "Task 4", "none"), {2: "reg.ts", 4: "reg.ts"}
        head = ["能用：甲，Task 1–3", "能用：乙，Task 4、5"]
        out, _ = self.run_(self.chain(*needs, head=head, files=files))
        self.assertEqual(self.groups(out), ["Task 2, Task 1, Task 3", "Task 4, Task 5", "Task 6"])   # 2 with 1 although unrelated: 3 needs both
        self.assertIn(" 2. Task 4, Task 5\n    after: Task 2\n", out)                              # the same file, another thing
        out, _ = self.run_(self.chain(*needs, head=head[::-1]))
        self.assertEqual(self.groups(out), ["Task 4, Task 5", "Task 1, Task 2, Task 3", "Task 6"])
        self.assertEqual(self.groups(self.run_(self.chain(*needs))[0]), ["Task 1", "Task 2, Task 3", "Task 4, Task 5", "Task 6"])

    def test_a_task_that_waits_for_something_outside_is_alone_and_not_now(self):
        out, _ = self.run_(self.chain("none", "Task 1", "Task 2", "none", more={2: "- 等：0.9 發布"}))
        self.assertEqual(self.groups(out), ["Task 1", "Task 2", "Task 3", "Task 4"])
        self.assertIn(" 2. Task 2\n    after: Task 1\n    waits for: 0.9 發布\n", out)
        out, _ = self.run_(self.chain("none", "none", more={1: "- 等：你的決定"}))
        self.assertIn(" 1. Task 1\n    waits for: 你的決定\n", out)
        self.assertIn("Task 2  [now]", out)

    def test_what_is_done_is_left_out(self):
        out, files = self.run_(self.chain("none", "Task 1", "Task 2", "Task 3", "Task 1", head=["已完成：Task 1–2"]), "--out", "out")
        self.assertEqual(self.groups(out), ["Task 3, Task 4", "Task 5"])
        self.assertNotIn("after:", out)
        self.assertIn("longest chain: 2 of 3 tasks: Task 3 > Task 4\n", out)
        self.assertEqual(self.groups(self.run_(self.chain("none", "Task 1", head=["已完成：Task 1、2"]))[0]), [])

    def test_a_mark_that_names_no_task_stops(self):
        for line in ("能用：甲", "第一版：全部", "第一版：Task 9", "能用：甲，Task 1–9", "已完成：Task 7"):
            self.run_(self.chain("none", "Task 1", head=[line]), want=1)

    def test_every_task_once_and_no_two_groups_wait_for_each_other(self):
        rnd = random.Random(1)
        for _ in range(60):
            n = rnd.randint(2, 14)
            needs = [", ".join("Task %d" % m for m in rnd.sample(range(1, k), min(k - 1, rnd.randint(0, 2)))) or "none" for k in range(1, n + 1)]
            cut = sorted(rnd.sample(range(1, n + 1), 2))
            head = [["能用：甲，Task 1–%d" % cut[0], "能用：乙，Task %d–%d" % (cut[0] + 1, cut[1])], ["第一版：Task %d" % cut[0]], []][rnd.randint(0, 2)]
            plan = self.chain(*needs, head=head, files={k: "s%d.ts" % rnd.randint(1, 9) for k in range(1, n + 1)}, more={cut[1]: "- 等：x"} if rnd.random() < .3 else {})
            groups = [g.split(", ") for g in self.groups(self.run_(plan)[0])]
            self.assertEqual(sorted(t for g in groups for t in g), sorted("Task %d" % k for k in range(1, n + 1)), plan)
            before = set()
            for g in groups:
                self.assertLessEqual(len(g), 3)
                for t in g:   # what it needs stands in a group before it, or before it in its own
                    self.assertLessEqual({w for w in needs[int(t[5:]) - 1].split(", ") if w != "none"}, before, plan)
                    before.add(t)

    def test_no_group_stands_before_what_it_waits_for(self):
        spec = importlib.util.spec_from_file_location("plan_slice", SCRIPT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        for seed in range(3000):   # also with tasks that are done, that wait for something outside, and of several plans
            rnd = random.Random(seed)
            names = ["t%d" % k for k in range(rnd.randint(2, 12))]
            waits = {n: set(rnd.sample(names[:k], min(k, rnd.randint(0, 3)))) for k, n in enumerate(names)}
            items = [{"name": n, "plan": "p%d" % (k % 2), "order": k % 2, "hold": rnd.random() < .15, "late": rnd.random() < .7, "things": 2, "use": rnd.randint(0, 2)} for k, n in enumerate(names)]
            done = {n for n in names if rnd.random() < .2}
            before, groups = set(done), module.cut(items, waits, done, 3)
            for t in [t for g in groups for t in g]:
                self.assertLessEqual(waits[t], before, "seed %d: %s" % (seed, groups))
                before.add(t)
            self.assertEqual((before, sum(map(len, groups))), (set(names), len(names) - len(done)), "seed %d" % seed)

    def test_a_start_without_a_real_run_is_not_cut(self):
        def plan(first="", second="", head=""):
            return "# Plan\n\n%s\n" % head + self.task(1, "none") + first + "\n" + self.task(2, "none") + "\n" + self.task(3, "Task 1") + second + "\n"
        good = "- 實跑：`docker compose up -d` → prints the address"
        for bad in ("", "- 實跑：", "- 實跑：`app up`", "- 實跑：app up → healthy", "- 實跑：`app up` →\n\nSteps", "Run: `pytest` → ok", "- Run: `pytest` → ok", "```\n- 實跑：`a` → b\n```", "~~~\n- 實跑：`a` → b\n~~~"):
            out, files = self.run_(plan(bad), "--out", "out", want=1, real=False)
            self.assertEqual(self.groups(out), [], bad)
            self.assertEqual(files, {}, bad)
        for ok in (good, "- **實跑**：`a`（空資料夾） → b", "- Real run: `a` -> b"):
            self.assertEqual(len(self.groups(self.run_(plan(ok), real=False)[0])), 2, ok)
        self.run_(self.chain("none", "none", more={1: "- 等：x\n" + good}), want=1, real=False)   # it cannot start yet
        out, _ = self.run_(plan("", good), real=False)                # 3 is in the group of 1
        self.assertNotIn("實跑過", out)                                # nothing waits for a line in the plan: each merge has the check
        said = "no line 額度到上限"
        self.assertIn(said, out)
        for no in ("- 額度到上限：繼續／關鍵路徑／等重置", "本計畫的額度到上限：繼續", "```\n額度到上限：繼續\n```"):   # the form, a sentence, an example
            self.assertIn(said, self.run_(plan(good, head=no), real=False)[0], no)
        self.assertNotIn(said, self.run_(plan(good, head="- 額度到上限：繼續（12-22 同意）"), real=False)[0])

    def test_no_tasks(self):
        self.run_("# Plan\n\nnothing\n", want=1)

    def shared(self, out):
        lines = out.split("files changed by two or more tasks:", 1)[1].split("\n")[1:]
        lines = lines[:next((i for i, l in enumerate(lines) if not l.startswith("  ")), len(lines))]
        return {l.split(": ")[0].strip(): l.split(": ", 1)[1] for l in lines}

    def test_a_change_comes_after_the_create(self):
        out, _ = self.run_(RELAY)
        self.assertEqual(self.groups(out), ["Task 1, Task 2", "Task 3", "Task 4"])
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
        at = {t: n for n, t in enumerate(", ".join(self.groups(out)).split(", "))}
        for a, b in ((3, 6), (5, 6), (6, 7), (2, 4), (1, 8), (9, 10)):   # 2 and 4 both change main.ts, 1 creates the limits file
            self.assertLess(at["Task %d" % a], at["Task %d" % b])
        self.assertIn("tasks without Files: none", out)

    def test_a_folder_waits_for_the_files_in_it(self):
        out, _ = self.run_(RELAY + "\n### Task 5: snapshot\n\n**Files:**\n- Modify: `lib` snapshot of the tests\n")
        self.assertIn("Task 5\n    after: Task 1, Task 2, Task 3, Task 4\n", self.run_(RELAY + "\n### Task 5: snapshot\n\n**Files:**\n- Modify: `lib` x\n", "--max", "1")[0])
        self.assertNotIn("  lib:", out)

    def test_tasks_without_files_are_named_and_wait(self):
        out, _ = self.run_(RELAY.replace("**Files:**\n- Create: `lib/other.ts`\n", "No list.\n"))
        self.assertIn("tasks without Files: Task 3", out)
        self.assertEqual(self.groups(out), ["Task 1, Task 2, Task 3", "Task 4"])

    def task(self, n, needs=None, path=None):
        return "### Task %d: t\n\n**Files:**\n- Create: `%s`\n%s\n" % (n, path or "src/f%d.ts" % n, "" if needs is None else "- Needs: %s\n" % needs)

    def test_needs_order_the_tasks_and_name_the_longest_chain(self):
        plan = "# Plan\n\n" + self.task(1, "none") + self.task(2, "Task 4（its keys）") + self.task(3, "Task 1") + self.task(4, "Task 1、Task 3") + self.task(5)
        out, _ = self.run_(plan, "--max", "1")
        self.assertEqual(self.groups(out), ["Task 1", "Task 3", "Task 4", "Task 2", "Task 5"])   # 2 needs a later one
        self.assertIn("longest chain: 4 of 5 tasks: Task 1 > Task 3 > Task 4 > Task 2", out)
        self.assertIn("tasks without Needs: Task 5", out)
        self.assertIn(" 3. Task 4\n    after: Task 1, Task 3\n", out)

    def test_a_shared_file_does_not_turn_a_need_around(self):
        out, _ = self.run_("# Plan\n\n" + self.task(1, "Task 2", "a.ts") + self.task(2, "none", "a.ts"))
        self.assertEqual(self.groups(out), ["Task 2, Task 1"])

    def test_needs_that_make_no_sense_stop(self):
        for needs in ("Task 9", "Task 1", "the api", "", "web#1", "none,"):
            self.run_("# Plan\n\n" + self.task(1, needs), want=1)
        self.run_("# Plan\n\n" + self.task(1, "Task 2") + self.task(2, "Task 1"), want=1)

    def test_needs_go_on_in_the_next_lines(self):
        for more in ("Task 1,\n  Task 2", "Task 1\n    Task 2（its keys）"):
            out, _ = self.run_("# Plan\n\n" + self.task(1, "none") + self.task(2, "none") + self.task(3, more), "--max", "1")
            self.assertIn("    after: Task 1, Task 2\n", out)
        for more in ("Task 1,\nTask 2", "Task 1\n  - Task 2", "\n  - Task 1\n  - Task 2（its keys）", "Task 1\nTask 2"):
            out, _ = self.run_("# Plan\n\n" + self.task(1, "none") + self.task(2, "none") + self.task(3, more), "--max", "1")
            self.assertIn("    after: Task 1, Task 2\n", out, more)
        out, _ = self.run_("# Plan\n\n" + self.task(1, "none") + self.task(2, "Task 1\n- Note: not a need\n**Steps**"), "--max", "1")
        self.assertIn("    after: Task 1\n", out)
        self.run_("# Plan\n\n" + self.task(1, "none") + self.task(2, "Task 1\nand the rest"), want=1)

    def uses(self, n, consumes, needs=None):
        return self.task(n, needs) + "**Interfaces:**\n- Consumes: %s\n- Produces: `x%d()`\n\n" % (consumes, n)

    def test_a_task_without_needs_waits_for_what_its_consumes_line_names(self):
        plan = "# Plan\n\n" + self.task(1) + self.task(2) + self.task(3) + self.uses(4, "§3 `Money`；Task 1、3、05 的 `adapt`") \
            + self.uses(5, "Task 2–3 `x`, Task 5 itself") + self.uses(6, "nothing of a task")
        out, _ = self.run_(plan, "--max", "1")
        self.assertIn(" 4. Task 4\n    after: Task 1, Task 3\n 5. Task 5\n    after: Task 2, Task 3\n", out)   # 05 is a plan, not Task 5
        self.run_("# Plan\n\n" + self.uses(1, "Task 2 `NotifyDeps`") + self.uses(2, "Task 1"), want=1)   # a circle: a person decides
        out, _ = self.run_("# Plan\n\n" + self.uses(1, "Task 2 `NotifyDeps`", "none (Task 2: stand-in)") + self.uses(2, "Task 1"))
        self.assertEqual(self.groups(out), ["Task 1, Task 2"])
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
        self.assertEqual(self.groups(out), [])                                                    # nothing is cut
        for needs in ("Task 2, Task 3", "Task 2（Task 3：型別寫在計畫裡，用替身）", "Task 2 (Task 3: stand-in)"):
            out, _ = self.run_(head + self.uses(4, "Task 1；Task 2 `a`；Task 3 `b`", needs), "--max", "1")   # Task 1 through Task 2
            self.assertIn("Task 4\n    after: Task 2", out, needs)
        self.assertIn("Task 4\n    after: Task 2\n", out)                                 # a stand-in: no wait for Task 3...
        out, _ = self.run_(head + self.uses(4, "Task 3 `b`", "none (Task 3: stand-in)"))
        self.assertIn("Task 4  [now]", out)                                                 # ...so it starts at once

    def test_a_number_may_stand_right_before_the_title(self):
        for mark in ("：標題", "（標題）", ":title", ": title", ""):
            out, _ = self.run_("# Plan\n\n### Task 1%s\n- Create: `a.ts`\n\n### Task 2%s\n- Create: `b.ts`\n" % (mark, mark))
            self.assertEqual(self.groups(out), ["Task 1", "Task 2"], mark)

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
            self.assertEqual(self.groups(r.stdout), ["06-api#1, 06-api#2", "07-web#1, 07-web#2"])   # one agent, one plan; the plan given first stands first
            self.assertEqual(self.groups(subprocess.run([*args[:2], args[3], args[2]], capture_output=True, text=True).stdout)[0], "07-web#1")
            with open(d + "/out/02-07-web-1-2.md") as f:
                self.assertTrue(f.read().startswith("# x-07-web"))
            with open(d + "/x-07-web.md", "a") as f:
                f.write(self.task(3, "x#1", "web/c.ts"))                                 # x is in both names
            self.assertEqual(subprocess.run(args, capture_output=True).returncode, 1)


if __name__ == "__main__":
    unittest.main()
