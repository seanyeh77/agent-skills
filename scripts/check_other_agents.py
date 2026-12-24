#!/usr/bin/env python3
"""What agent tools other than Claude Code need of this repository; prints what is wrong, exit code 1. check.sh runs it.

  - Codex reads .agents/plugins/marketplace.json in place of .claude-plugin/marketplace.json: the same plugins with the same
    sources, but for CLAUDE_ONLY, whose hooks change the settings of Claude Code or call it
  - AGENTS.md is a link to CLAUDE.md
  - the frontmatter of a SKILL.md is read as strict YAML: a plain text with ": " or " #" in it is an error, and the skill is
    skipped without a word. A description has at most 1024 characters (agentskills.io/specification)"""
import json, pathlib, re, sys

CLAUDE_ONLY = {"all", "notify-when-needed"}
QUOTED = re.compile(r'"(?:[^"\\]|\\.)*"')
NOT_PLAIN = re.compile(r""": | #|:$|^[\s"'&*!|>%@`\[\]{}#,?-]""")


def problems(root):
    load = lambda name: json.loads((root / name).read_text(encoding="utf-8"))["plugins"]
    claude = {p["name"]: p["source"] for p in load(".claude-plugin/marketplace.json") if p["name"] not in CLAUDE_ONLY}
    codex = {p["name"]: p["source"]["path"] for p in load(".agents/plugins/marketplace.json")}
    for name in sorted(set(claude) | set(codex)):
        if claude.get(name) != codex.get(name):
            yield "%s: not the same in .claude-plugin/marketplace.json and .agents/plugins/marketplace.json" % name
    if (root / "AGENTS.md").resolve() != (root / "CLAUDE.md").resolve():
        yield "AGENTS.md must be a link to CLAUDE.md"
    for f in sorted(root.glob("plugins/*/skills/*/SKILL.md")):
        head = f.read_text(encoding="utf-8").split("---\n")[1]
        for key, value in re.findall(r"(?m)^([\w-]+):[ \t]*(.*)$", head):
            if not QUOTED.fullmatch(value) and NOT_PLAIN.search(value):
                yield "%s: put the %s in double quotes" % (f.relative_to(root), key)
            if key == "description" and len(value.strip('"')) > 1024:
                yield "%s: the description has %d characters, at most 1024" % (f.relative_to(root), len(value))


if __name__ == "__main__":
    found = list(problems(pathlib.Path(__file__).resolve().parent.parent))
    print("\n".join(found))
    sys.exit(bool(found))
