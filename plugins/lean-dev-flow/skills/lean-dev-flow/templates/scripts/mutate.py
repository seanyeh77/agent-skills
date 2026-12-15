#!/usr/bin/env python3
"""Plants one mistake at a time and shows which ones the tests miss.

    scripts/mutate.py LIST.json [--setup CMD] [--dir COPY] [--timeout 120]

LIST.json: [{"file": "src/money.ts", "old": "a < b", "new": "a <= b", "test": "npm test -- money"}, ...]
"old" must occur exactly once in the file. "test" runs in a shell at the top of the copy; run only the tests that matter.
Works in a temporary git worktree of HEAD (commit first), never in your checkout. --setup installs dependencies there.
--dir uses an existing copy (another worktree) instead; it must have no uncommitted changes.
Exit code: 0 all caught, 1 some missed, 2 the list or the unchanged tests are wrong, so the result says nothing.

    scripts/mutate.py --propose FILE... [--base REF] [--max-per-file 8] > LIST.json
    scripts/mutate.py --uncovered LIST.json... [--base REF]
    scripts/mutate.py --lint LIST.json...

--propose writes candidates for the lines changed since REF, the same kinds every time, so the choice is not the
implementer's: < <=, > >=, === !==, the two sides of ??, || &&, an `if (...) return/throw` guard removed, nullif(x, 0)
unwrapped, inner join left join, a number +1 and -1, the comparator of .sort( reversed. Read them, drop the ones that
change nothing, check the "test" commands; an empty one means no test file was found (listed on stderr). The command
follows the lock file (pnpm-lock.yaml: pnpm exec, yarn.lock: yarn, bun.lock(b): bunx, else npx). Comments are skipped.
--uncovered names the functions (TypeScript export function / export const x = ( ; Python def) that changed since REF
and that no entry of the lists falls in; test files and .d.ts are left out. Exit code 1 when there are some.
--lint runs no test: it checks that every "old" still occurs exactly once in its file, so a list that went stale after
a refactor shows up in the quick checks. Exit code 2 when one does not.
REF defaults to the merge-base with main (or master), so the whole branch counts; on main itself, the uncommitted changes.
"""
import argparse, collections, glob, json, os, re, shutil, signal, subprocess, sys, tempfile


# A change of the same length within one second looks unchanged to Python, which would then run the old .pyc.
ENV = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}


def git(top, *args):
    return subprocess.run(["git", "-C", top, *args], check=True, capture_output=True, text=True).stdout.strip()


def run(cmd, top, timeout):
    """(exit code or None after the timeout, output). Ends everything the command started."""
    with tempfile.TemporaryFile("w+", errors="replace") as out:
        p = subprocess.Popen(cmd, shell=True, cwd=top, env=ENV, stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            code = p.wait(timeout)
        except subprocess.TimeoutExpired:
            code = None
        finally:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            p.wait()
        out.seek(0)
        return code, out.read()


def broken(message, output=""):
    print(message + "".join("\n    " + line for line in output.splitlines()[-15:]))
    return 2


def check(items, top, timeout):
    for cmd in dict.fromkeys(i["test"] for i in items):
        code, output = run(cmd, top, timeout)
        if code != 0:
            return broken("the tests fail without any mistake (%s): %s" % ("timeout" if code is None else "exit %d" % code, cmd), output)
    tally, wrong = collections.defaultdict(list), 0
    for i in items:
        path = os.path.join(top, i["file"])
        try:
            with open(path, encoding="utf-8", newline="") as f:
                before = f.read()
            n = before.count(i["old"])
        except OSError:
            n = -1
        if n != 1 or i["old"] == i["new"]:
            why = "no such file" if n < 0 else "old and new are the same" if n == 1 else '"old" occurs %d times, not once' % n
            result, wrong = "LIST ERROR, %s" % why, wrong + 1
        else:
            try:
                with open(path, "w", encoding="utf-8", newline="") as f:
                    f.write(before.replace(i["old"], i["new"]))
                code, _ = run(i["test"], top, timeout)
            finally:
                with open(path, "w", encoding="utf-8", newline="") as f:
                    f.write(before)
            result = "caught (timeout)" if code is None else "caught" if code else "MISSED"
            tally[i["file"]].append(code != 0)
        print("%-17s %s: %s -> %s" % (result, i["file"], " ".join(i["old"].split())[:60], " ".join(i["new"].split())[:60]), flush=True)
    for file, caught in tally.items():
        print("%s: %d of %d caught" % (file, sum(caught), len(caught)))
    if wrong:
        return broken("%d entries of the list are wrong: correct them and run again" % wrong)
    return 0 if all(all(c) for c in tally.values()) else 1


def default_base(top):
    for main in ("main", "master", "origin/main", "origin/master"):
        r = subprocess.run(["git", "-C", top, "merge-base", "HEAD", main], capture_output=True, text=True)
        if r.returncode == 0:
            return r.stdout.strip()
    return "HEAD"


def changed_lines(top, base, file):
    """Line numbers (from 1) of FILE as it is now that differ from BASE."""
    out = subprocess.run(["git", "-C", top, "diff", "-U0", "--no-color", "--no-ext-diff", base, "--", file],
                         capture_output=True, text=True).stdout
    if not out and file not in git(top, "ls-files", "--", file).splitlines():
        out = "@@ -0,0 +1,%d @@" % 10**9                 # a new file that git does not know yet: all of it
    lines = set()
    for m in re.finditer(r"(?m)^@@ -\S+ \+(\d+)(?:,(\d+))? @@", out):
        start, n = int(m[1]), int(m[2] if m[2] is not None else 1)
        lines.update(range(start, start + n))
    return lines


# (kind, pattern, replacement): the replacement is a function of the match. Run on one line at a time.
OPS = {"<": "<=", "<=": "<", ">": ">=", ">=": ">", "===": "!==", "!==": "===", "==": "!=", "!=": "==", "||": "&&", "&&": "||"}
OPERAND = r"[\w$.'\"\[\]]+(?:\([^()]*\))?"
KINDS = [
    ("comparison", re.compile(r"(?<=\s)(<=|>=|<|>|===|!==|==|!=)(?=\s)"), lambda m: OPS[m[1]]),
    ("??", re.compile(r"(%s) \?\? (%s)" % (OPERAND, OPERAND)), lambda m: "%s ?? %s" % (m[2], m[1])),
    ("and/or", re.compile(r"(?<=\s)(\|\||&&)(?=\s)"), lambda m: OPS[m[1]]),
    ("guard", re.compile(r"^[ \t]*if\b.*\b(return|throw|raise)\b.*$"), lambda m: None),
    ("nullif", re.compile(r"(?i)nullif\(((?:[^(),]|\([^()]*\))+),\s*0\)"), lambda m: m[1]),
    ("join", re.compile(r"(?i)\b(inner|left)( join)\b"),
     lambda m: ("left" if m[1].islower() else "LEFT" if m[1].isupper() else "Left") + m[2] if m[1].lower() == "inner"
     else ("inner" if m[1].islower() else "INNER" if m[1].isupper() else "Inner") + m[2]),
    ("sort", re.compile(r"\.sort\(\s*\(\s*(\w+)\s*,\s*(\w+)\s*\)"), lambda m: ".sort((%s, %s)" % (m[2], m[1])),
    ("number+1", re.compile(r"(?<![\w.$])(\d+)(?![\w.])"), lambda m: str(int(m[1]) + 1)),
    ("number-1", re.compile(r"(?<![\w.$])([1-9]\d*)(?![\w.])"), lambda m: str(int(m[1]) - 1)),
]


def unique(text, start, end, rep):
    """(old, new) around text[start:end] -> rep, widened until old occurs once in text, or None."""
    ls = text.rfind("\n", 0, start) + 1
    le = text.find("\n", end)
    le = len(text) if le < 0 else le
    a = start
    while a > ls and not text[a - 1].isspace():
        a -= 1
    while a > ls and text[a - 1].isspace():
        a -= 1
    while a > ls and not text[a - 1].isspace():
        a -= 1
    b = end
    while b < le and text[b].isspace():
        b += 1
    while b < le and not text[b].isspace():
        b += 1
    first = ls + len(text[ls:le]) - len(text[ls:le].lstrip())
    windows = ([(start, end)] if re.search(r"\s", text[start:end]) else []) + [(a, b), (min(first, start), le)]
    lo, hi = ls, le
    for _ in range(3):
        lo = text.rfind("\n", 0, max(lo - 1, 0)) + 1 if lo > 0 else 0
        windows.append((lo, hi))
        n = text.find("\n", hi + 1)
        hi = len(text) if n < 0 or hi >= len(text) else n
        windows.append((lo, hi))
    for a, b in windows:
        a, b = min(a, start), max(b, end)
        old = text[a:b]
        if old.strip() and text.count(old) == 1:
            return old, text[a:start] + rep + text[end:b]
    return None


def guess_test(top, file):
    """A command that runs the test file of FILE, or "" when there is none next to it or by the same name."""
    stem, ext = os.path.splitext(os.path.basename(file))
    names = [stem + ".test" + ext, stem + ".spec" + ext, "test_" + stem + ext, stem + "_test" + ext]
    if ext in (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"):
        names += [stem + ".test.ts", stem + ".test.js", stem + ".spec.ts"]
    here = os.path.dirname(file)
    near = [os.path.join(d, n) for d in (here, os.path.join(here, "test"), os.path.join(here, "tests"),
                                         os.path.join(here, "__tests__"), os.path.join(os.path.dirname(here), "test"),
                                         os.path.join(os.path.dirname(here), "tests")) for n in names]
    found = next((p for p in near if os.path.isfile(os.path.join(top, p))), None)
    if not found:
        tracked = git(top, "ls-files").splitlines()
        found = next((p for p in tracked if os.path.basename(p) in names), None)
    if not found:
        return ""
    found = os.path.normpath(found)
    if found.endswith(".py"):
        pytest = any(os.path.exists(os.path.join(top, x)) for x in ("pytest.ini", "conftest.py", "tox.ini")) or \
            "pytest" in (open(os.path.join(top, "pyproject.toml")).read() if os.path.exists(os.path.join(top, "pyproject.toml")) else "")
        return ("python3 -m pytest -q " if pytest else "python3 ") + found
    pkg = ""
    if os.path.exists(os.path.join(top, "package.json")):
        pkg = open(os.path.join(top, "package.json")).read()
    runner = next((r for lock, r in (("pnpm-lock.yaml", "pnpm exec "), ("yarn.lock", "yarn "), ("bun.lockb", "bunx "),
                                      ("bun.lock", "bunx ")) if os.path.exists(os.path.join(top, lock))), "npx ")
    if "jest" in pkg and "vitest" not in pkg:
        return runner + "jest " + found
    return runner + "vitest run " + found


def code_end(line, python):
    """Where the code of LINE ends: 0 for a comment line, else at a // (or #) comment outside quotes."""
    s = line.lstrip()
    if s.startswith("#") if python else (s.startswith(("//", "/*", "* ", "*/")) or s == "*"):
        return 0
    quote, i = None, 0
    while i < len(line):
        c = line[i]
        if quote:
            if c == "\\":
                i += 1
            elif c == quote:
                quote = None
        elif c in "'\"`":
            quote = c
        elif python and c == "#" or not python and line.startswith(("//", "/*"), i):
            return i
        i += 1
    return len(line)


def propose(top, files, base, most):
    out, unknown = [], []
    for file in files:
        rel = os.path.relpath(os.path.abspath(file), top)
        try:
            with open(os.path.join(top, rel), encoding="utf-8", newline="") as f:
                text = f.read()
        except OSError as e:
            print("%s: %s" % (file, e), file=sys.stderr)
            continue
        lines = changed_lines(top, base, rel)
        test = guess_test(top, rel)
        python = rel.endswith(".py")
        by_kind, seen, pos = collections.defaultdict(list), set(), 0
        for no, line in enumerate(text.splitlines(True), 1):
            if no in lines:
                body = line.rstrip("\r\n")
                body = body[:code_end(body, python)]
                for kind, pattern, fix in KINDS:
                    for m in pattern.finditer(body):
                        if kind == "guard":
                            start, end, rep = pos, pos + len(line), ""
                        else:
                            start, end, rep = pos + m.start(), pos + m.end(), fix(m)
                        pair = unique(text, start, end, rep)
                        if pair and pair not in seen and pair[0] != pair[1]:
                            seen.add(pair)
                            by_kind[kind].append({"file": rel, "old": pair[0], "new": pair[1], "test": test})
            pos += len(line)
        picked = []
        while len(picked) < most and any(by_kind.values()):     # one of each kind in turn, so that every kind is tried
            for kind, _, _ in KINDS:
                if by_kind[kind] and len(picked) < most:
                    picked.append(by_kind[kind].pop(0))
        if picked and not test:
            unknown.append(rel)
        out += picked
    print(json.dumps(out, indent=2, ensure_ascii=False))
    if unknown:
        print("no test file found, fill in \"test\": " + ", ".join(unknown), file=sys.stderr)
    return 0


DEF_TS = re.compile(r"^\s*export\s+(?:default\s+)?(?:async\s+)?function\*?\s+(\w+)|^\s*export\s+const\s+(\w+)\s*(?::[^=]+)?=\s*(?:async\s*)?\(")
DEF_PY = re.compile(r"^(\s*)(?:async\s+)?def\s+(\w+)")


def functions(text, file):
    """[(name, first line, last line)], lines from 1."""
    lines, found = text.splitlines(), []
    if file.endswith(".py"):
        for i, line in enumerate(lines):
            m = DEF_PY.match(line)
            if not m:
                continue
            end = i
            for j in range(i + 1, len(lines)):
                if lines[j].strip() and len(lines[j]) - len(lines[j].lstrip()) <= len(m[1]):
                    break
                if lines[j].strip():
                    end = j
            found.append((m[2], i + 1, end + 1))
        return found
    for i, line in enumerate(lines):
        m = DEF_TS.match(line)
        if not m:
            continue
        depth, opened, end = 0, False, len(lines) - 1
        for j in range(i, len(lines)):
            code = re.sub(r"//.*|'(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\"|`(?:\\.|[^`\\])*`", "", lines[j])
            depth += code.count("{") + code.count("(") - code.count("}") - code.count(")")
            opened = opened or "{" in code
            if depth <= 0 and (opened or code.rstrip().endswith(";")):
                end = j
                break
        found.append((m[1] or m[2], i + 1, end + 1))
    return found


TEST_FILE = re.compile(r"(^|/)(tests?|__tests__)/|\.(test|spec)\.\w+$|(^|/)test_\w+\.py$|_test\.py$|\.d\.[cm]?ts$")


def load(path):
    """The entries of a list, or raises ValueError."""
    with open(path, encoding="utf-8") as f:
        items = json.load(f)
    if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
        raise ValueError("not a list of entries")
    return items


def uncovered(top, paths, base):
    items = []
    for path in paths:
        try:
            items += load(path)
        except (OSError, ValueError) as e:
            return broken("%s: %s" % (path, e))
    files = [f for f in git(top, "diff", "--name-only", base, "--").splitlines()
             + git(top, "ls-files", "--others", "--exclude-standard").splitlines()
             if re.search(r"\.(py|tsx?|jsx?|mjs|cjs)$", f) and not TEST_FILE.search(f) and os.path.isfile(os.path.join(top, f))]
    missing = 0
    for file in dict.fromkeys(files):
        with open(os.path.join(top, file), encoding="utf-8", newline="") as f:
            text = f.read()
        lines = changed_lines(top, base, file)
        hits = set()
        for i in items:
            if i.get("file") == file and i.get("old") and i["old"] in text:
                at = text.index(i["old"])
                first = text.count("\n", 0, at) + 1
                hits.update(range(first, first + i["old"].count("\n") + 1))
        for name, a, b in functions(text, file):
            span = set(range(a, b + 1))
            if span & lines and not span & hits:
                print("%s:%d %s" % (file, a, name))
                missing += 1
    return 1 if missing else 0


def lint(top, paths):
    """Every "old" occurs exactly once in its file (paths from the top of the repository), without running tests."""
    total, wrong = 0, 0
    for path in paths:
        try:
            items = load(path)
        except (OSError, ValueError) as e:
            print("%s: %s" % (path, e))
            wrong += 1
            continue
        for n, i in enumerate(items, 1):
            total += 1
            file, old = str(i.get("file", "")), i.get("old")
            try:
                with open(os.path.join(top, file), encoding="utf-8", newline="") as f:
                    count = f.read().count(old) if isinstance(old, str) and old else -2
            except OSError:
                count = -1
            if count == 1 and old == i.get("new"):
                why = "old and new are the same"
            elif count == 1:
                continue
            else:
                why = {-1: "no such file", -2: '"old" is missing or empty'}.get(count, '"old" occurs %d times, not once' % count)
            print("%s:%d %s: %s (%s)" % (path, n, file, why, " ".join(str(old).split())[:60]))
            wrong += 1
    if wrong:
        print("%d of %d entries are stale or wrong: correct them" % (wrong, total))
        return 2
    print("%d entries in %d lists: every \"old\" occurs once" % (total, len(paths)))
    return 0


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--lint":
        ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
        ap.add_argument("--lint", nargs="+", metavar="LIST.json", required=True)
        return lint(git(".", "rev-parse", "--show-toplevel"), ap.parse_args().lint)
    if len(sys.argv) > 1 and sys.argv[1] in ("--propose", "--uncovered"):
        ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
        ap.add_argument("--propose", nargs="+", metavar="FILE")
        ap.add_argument("--uncovered", nargs="+", metavar="LIST.json")
        ap.add_argument("--base")
        ap.add_argument("--max-per-file", type=int, default=8)
        a = ap.parse_args()
        top = git(".", "rev-parse", "--show-toplevel")
        if a.base and subprocess.run(["git", "-C", top, "rev-parse", "--verify", "--quiet", a.base + "^{commit}"],
                                     capture_output=True).returncode:
            return broken("--base %s: no such commit here; pick one from git log --oneline" % a.base)
        base = a.base or default_base(top)
        if base == git(top, "rev-parse", "HEAD") and not a.base:
            base = "HEAD"
        return propose(top, a.propose, base, a.max_per_file) if a.propose else uncovered(top, a.uncovered, base)
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("list")
    ap.add_argument("--setup")
    ap.add_argument("--dir")
    ap.add_argument("--timeout", type=float, default=120)
    a = ap.parse_args()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))   # so that finally runs
    try:
        with open(a.list, encoding="utf-8") as f:
            items = json.load(f)
        ok = isinstance(items, list) and items and all(isinstance(i.get(k), str) for i in items for k in ("file", "old", "new", "test"))
    except (OSError, ValueError, AttributeError) as e:
        return broken("%s: %s" % (a.list, e))
    if not ok or any(not i["old"] or not i["test"].strip() for i in items):
        return broken('%s: a list of entries with "file", "old", "new" and "test" (not empty) is needed' % a.list)
    here = git(".", "rev-parse", "--show-toplevel")
    if a.dir:
        top = git(a.dir, "rev-parse", "--show-toplevel")
        if os.path.realpath(top) == os.path.realpath(here):
            return broken("--dir is this checkout: give a copy of it")
        if git(top, "status", "--porcelain"):
            return broken("--dir has uncommitted changes")
        return check(items, top, a.timeout)
    for file in dict.fromkeys(i["file"] for i in items):
        if git(here, "status", "--porcelain", "--", file):
            return broken("%s has changes that are not committed: the copy would not have them" % file)
    tmp = tempfile.mkdtemp(prefix="mutate-")
    top = os.path.join(tmp, "tree")
    try:
        git(here, "worktree", "add", "-q", "--detach", top, "HEAD")
        if a.setup:
            code, output = run(a.setup, top, 900)
            if code != 0:
                return broken("--setup failed", output)
        return check(items, top, a.timeout)
    finally:
        subprocess.run(["git", "-C", here, "worktree", "remove", "--force", top], capture_output=True)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
