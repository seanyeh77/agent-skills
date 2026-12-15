#!/usr/bin/env python3
"""Copy the text that several skills or agents of one plugin share into each of their SKILL.md or agents/*.md files.

    scripts/sync_shared.py           write the copies
    scripts/sync_shared.py --check   change nothing, exit 1 when a copy differs from its source

The source is plugins/<plugin>/shared/<name>.md. A SKILL.md or an agents/*.md takes it between these two lines:
    <!-- shared:<name> -->
    <!-- /shared:<name> -->
A copy instead of "read the other skill first", because such pointers are often not followed.
"""
import pathlib, re, sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
BLOCK = re.compile(r"(<!-- shared:([\w-]+) -->\n).*?(<!-- /shared:\2 -->)", re.S)


def main(check, root=ROOT):
    bad = []
    for plugin in sorted((root / "plugins").iterdir()):
        sources = {p.stem: p.read_text(encoding="utf-8").strip() + "\n" for p in plugin.glob("shared/*.md")}
        used = set()
        for f in sorted(plugin.glob("skills/*/SKILL.md")) + sorted(plugin.glob("agents/*.md")):
            text = f.read_text(encoding="utf-8")
            names = {m[1] for m in BLOCK.findall(text)}
            used |= names
            bad += ["%s: no source shared/%s.md" % (f.relative_to(root), n) for n in sorted(names - set(sources))]
            if text.count("<!-- shared:") != len(BLOCK.findall(text)) or text.count("<!-- /shared:") != len(BLOCK.findall(text)):
                bad.append("%s: a shared marker has no partner" % f.relative_to(root))
                continue
            new = BLOCK.sub(lambda m: m[1] + sources.get(m[2], "") + m[3] if m[2] in sources else m[0], text)
            if new != text:
                if check:
                    bad.append("%s: a shared block differs from its source, run scripts/sync_shared.py" % f.relative_to(root))
                else:
                    f.write_text(new, encoding="utf-8")
                    print("updated", f.relative_to(root))
        bad += ["%s: shared/%s.md is used by no skill or agent" % (plugin.relative_to(root), n) for n in sorted(set(sources) - used)]
    for b in bad:
        print(b, file=sys.stderr)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main("--check" in sys.argv[1:]))
