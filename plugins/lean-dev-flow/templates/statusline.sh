#!/usr/bin/env bash
# Status line for Claude Code that also saves the account's rate limits where lean-dev-flow's hooks read them
# (<config>/lean-dev-flow-usage.json); hooks do not get them. Shows model, context and both windows.
# Setup: references/new-project.md of the lean-dev-flow skill.
# rate_limits is there only for subscribers, and only after the first answer of a session. Without python3: nothing.
input=$(cat)
python3 -c '
import json, os, sys, time
try:
    d = json.loads(sys.argv[1])
except ValueError:
    sys.exit(0)
r = d.get("rate_limits") if isinstance(d, dict) else None
r = r if isinstance(r, dict) else {}
if r:
    try:
        path = os.path.join(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude"), "lean-dev-flow-usage.json")
        with open(path + ".tmp", "w") as f:
            json.dump({**r, "at": int(time.time())}, f)
        os.replace(path + ".tmp", path)
    except OSError:
        pass
def pct(k, label):
    v = (r.get(k) or {}).get("used_percentage")
    return "%s %d%%" % (label, v) if isinstance(v, (int, float)) else None
ctx = (d.get("context_window") or {}).get("used_percentage")
print(" | ".join(x for x in ((d.get("model") or {}).get("display_name"),
      "ctx %d%%" % ctx if isinstance(ctx, (int, float)) else None, pct("five_hour", "5h"), pct("seven_day", "7d")) if x))
' "$input" 2>/dev/null
exit 0
