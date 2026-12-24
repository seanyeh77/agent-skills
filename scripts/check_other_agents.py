#!/usr/bin/env python3
"""What agent tools other than Claude Code need of this repository; prints what is wrong, exit code 1. check.sh runs it.

  - Codex reads .agents/plugins/marketplace.json in place of .claude-plugin/marketplace.json: the same name and the same plugins
    with the same sources, but for CLAUDE_ONLY, whose hooks change the settings of Claude Code or call it
  - AGENTS.md is a link to CLAUDE.md
  - the frontmatter of a SKILL.md is read as strict YAML, and a skill with an error in it is skipped without a word. So only the
    simplest form is allowed: "key: value" on one line, in double quotes when the value has a sign that YAML may read in
    another way. A description has at most 1024 characters (agentskills.io/specification)"""
import json, pathlib, re, sys

CLAUDE_ONLY = {"all", "notify-when-needed"}
QUOTED = re.compile(r'"(?:[^"\\]|\\.)*"')
NOT_PLAIN = re.compile(r""":\s|\s#|:$|^[\s"'&*!|>%@`\[\]{}#,?~-]|^(null|true|false|yes|no|on|off|[\d.]+)$""", re.I)


def problems(root):
    claude, codex = (json.loads((root / d / "marketplace.json").read_text(encoding="utf-8")) for d in (".claude-plugin", ".agents/plugins"))
    if claude["name"] != codex["name"]:
        yield "the two marketplace.json have different names"
    want = sorted((p["name"], p["source"]) for p in claude["plugins"] if p["name"] not in CLAUDE_ONLY)
    have = sorted((p["name"], p["source"]["path"] if p["source"].get("source") == "local" else "not local") for p in codex["plugins"])
    for name in sorted({n for n, _ in want + have}):
        if [p for p in want if p[0] == name] != [p for p in have if p[0] == name]:
            yield "%s: not the same in .claude-plugin/marketplace.json and .agents/plugins/marketplace.json" % name
    if (root / "AGENTS.md").resolve() != (root / "CLAUDE.md").resolve():
        yield "AGENTS.md must be a link to CLAUDE.md"
    for f in sorted(root.glob("plugins/*/skills/*/SKILL.md")):
        name = f.relative_to(root)
        head = re.match(r"---\n(.*?\n)---\n", f.read_text(encoding="utf-8"), re.S)
        if not head:
            yield "%s: no frontmatter between two lines ---" % name
            continue
        found = {}
        for line in head[1].splitlines():
            m = re.fullmatch(r"([\w-]+): +(\S.*)", line)
            if not m:
                yield "%s: not \"key: value\" on one line: %s" % (name, line[:60])
                continue
            if m[1] in found:
                yield "%s: %s is there twice" % (name, m[1])
            found[m[1]] = m[2]
            if QUOTED.fullmatch(m[2]):
                try:
                    json.loads(m[2])            # what JSON can read, YAML can too
                except ValueError:
                    yield "%s: the %s has a \\ or a tab that not every YAML reader takes" % (name, m[1])
            elif NOT_PLAIN.search(m[2]):
                yield "%s: put the %s in double quotes" % (name, m[1])
        size = len(found.get("description", "").strip('"'))
        if not 0 < size <= 1024:
            yield "%s: the description has %d characters, it must have 1 to 1024" % (name, size)


if __name__ == "__main__":
    found = list(problems(pathlib.Path(__file__).resolve().parent.parent))
    print("\n".join(found))
    sys.exit(bool(found))
