#!/usr/bin/env python3
"""Stop hook: when the main conversation ends a turn with a 需要你決定 or 決定單 section (a line starting with # that holds
one of them, as the 決定單 in references/acceptance.md has), that section must be readable without knowing the code.
Sends the turn back once when it uses more than two names from the program (`code`, snake_case, camelCase, PascalCase,
key=value, section numbers) or does not say how far a yes goes: no line that, without list marks and bold, starts with
同意 and then has 後 and 做到 (「同意後我會做到：…」, also 「同意 A 後我會做到：…」). Messages without that heading are
not checked: guessing a question from plain words sent back messages that asked nothing.

The section starts at the first such heading and ends at the next heading of the same level or higher. A heading that
says there is nothing (「需要你決定：無」, 「0 件」, 「沒有需要你決定」) is no section.

LEAN_DEV_FLOW_ASK=off turns it off; LEAN_DEV_FLOW_ASK_ALLOW="Word,Other" adds names that are fine to use.
A question asked with the question tool is not seen. Anything unexpected means it says nothing; it never fails."""
import json, os, re, sys

ASKS = re.compile(r"需要你決定|決定單")
ASK_HEADING = re.compile(r"^\s*(#+)")         # 行首 # 開頭: also #需要你決定 without a space
NOTHING = re.compile(r"^(?:的事|事項)?\s*[：:]?\s*(?:無|沒有|(?<!\d)0\s*件)")
NOT_BEFORE = re.compile(r"(?:沒有|不需要|無)$")
HEADING = re.compile(r"^(#{1,6})\s")
NAMES = (
    re.compile(r"`[^`\n]+`"),                                # code
    re.compile(r"\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b"),        # snake_case
    re.compile(r"\b[a-z]+[A-Z][A-Za-z0-9]*\b"),              # camelCase
    re.compile(r"\b(?:[A-Z][a-z0-9]+){2,}\b"),               # PascalCase of two words or more
    re.compile(r"\b[A-Za-z_]\w*=[\w'\"]+"),                  # key=value
    re.compile(r"§\s*\d[\d.]*\d|§\s*\d"),                    # a section number of some document
)
FINE = {"GitHub", "GitLab", "JavaScript", "TypeScript", "PostgreSQL", "MySQL", "iPhone", "iPad", "macOS", "YouTube",
        "LinkedIn", "PayPal", "WhatsApp", "OpenAI", "DevOps", "WiFi"}
SCOPE = re.compile(r"^同意.*?後.*?做到")                        # on one line, after MARKS
MARKS = re.compile(r"^\s*(?:(?:[-*+>]|\d+[.)])\s+|\*\*|__)*")       # list marks, quotes and bold in front
MOST = 2            # names from the program that may stay (a product name, a file the user asked about)


def asking_part(text):
    """The 需要你決定 or 決定單 section, or None when the message has none."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        h = ASK_HEADING.match(line)
        m = h and next((m for m in ASKS.finditer(line)
                        if not NOT_BEFORE.search(line[:m.start()]) and not NOTHING.match(line[m.end():])), None)
        if m:
            break
    else:
        return None
    level = min(len(h[1]), 6)
    end = next((j for j in range(i + 1, len(lines)) if 0 < heading_level(lines[j]) <= level), len(lines))
    return "\n".join(lines[i:end])


def heading_level(line):
    """1 to 6 for a Markdown heading, 0 for any other line."""
    m = HEADING.match(line)
    return len(m[1]) if m else 0


def problems(text):
    part = asking_part(text)
    if part is None:
        return []
    fine = FINE | {w.strip() for w in os.environ.get("LEAN_DEV_FLOW_ASK_ALLOW", "").split(",") if w.strip()}
    names = []
    for pattern in NAMES:
        for m in pattern.finditer(part):
            w = m[0].strip("`")                      # `a_b` and a_b are one name
            if w not in fine and w not in names:
                names.append(w)
    out = []
    if len(names) > MOST:
        out.append("用了程式或文件裡的名稱：%s%s。改成使用者看得到的說法，每題先寫他會遇到的情況（具體例子與數字）。"
                   % ("、".join(names[:8]), " 等 %d 個" % len(names) if len(names) > 8 else ""))
    if not any(SCOPE.match(MARKS.sub("", line, count=1)) for line in part.splitlines()):
        out.append("沒有寫「同意後我會做到：…」（實作、合併到本機主幹、推送、部署各做不做），使用者說好時範圍不清。")
    return out


def main():
    if os.environ.get("LEAN_DEV_FLOW_ASK", "").strip().lower() in ("off", "0", "false", "no"):
        return
    call = json.load(sys.stdin)
    if call.get("agent_id") or call.get("stop_hook_active"):
        return
    text = call.get("last_assistant_message")
    bad = problems(text) if isinstance(text, str) else []
    if bad:
        print(json.dumps({"decision": "block", "reason":
              "這則訊息要使用者做決定，但他不讀程式（lean-dev-flow，只退回一次；關閉：LEAN_DEV_FLOW_ASK=off）：" + "".join(bad) +
              "照 references/acceptance.md 的「決定單」重寫要他決定的那一段：情況、選項與各自的結果、建議、不決定會怎樣、"
              "同意後做到哪一步。程式名稱留在報告檔。"}, ensure_ascii=False))


if __name__ == "__main__":
    try:
        import hook_log   # next to this file: counts what the hook did
    except Exception:
        hook_log = None
    if hook_log:
        hook_log.run("plain_ask", main)
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
