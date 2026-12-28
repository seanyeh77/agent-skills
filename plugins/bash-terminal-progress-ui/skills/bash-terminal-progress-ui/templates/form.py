"""One page with every question on it, for a program that has many: answers changed in any order, checked while typing.
Optional: copy it beside ui.py (1.6.0 or later).

    answers = {}                                        # kept by the caller: a form opened again starts from them
    form(ui, "New server", [
        Field("name", "Name", check=lambda a: None if a.isalnum() else "letters and digits"),
        Field("os", "System", "debian", [("debian", "13", ""), ("ubuntu", "26.04", "no image yet")]),
        Field("tools", "Tools", [], [("git", "", ""), ("docker", "", "")], many=True),
        Field("ssh", "Open ssh", True, hint="port 22"),
    ], answers, preview=lambda a: [f"make-server {a['name']}"], run="Create")

Try it: python3 form.py demo (with ui.py beside it)"""
# >>> bash-terminal-progress-ui form.py (keep this line and the last one: check_terminal.py compares what is between them)

class Field:
    """OPTIONS as for ui.menu: a list opens with Enter, and the answer is a name (MANY: a list of names); [] is an error to see. DEFAULT
    True or False: a box. Otherwise text; EMPTY says what no answer means (without it an answer is needed). CHECK(answer): what is wrong, or None."""
    def __init__(self, key, label, default="", options=None, many=False, check=None, hint="", empty=None):
        self.key, self.label, self.default, self.options, self.many = key, label, default, options, many
        self.check, self.hint, self.empty = check, hint, empty
        self.box = isinstance(default, bool)

    def names(self):
        return [o[0] for o in self.options if not o[2]]

    def start(self, answers):
        """its answer: the one from before, as far as it is still one of the options, or the default"""
        value = answers.get(self.key, self.default)
        if self.options is None:
            return value
        names = self.names()
        if self.many:
            return [v for v in value if v in names]
        return next((v for v in (value, self.default, *names) if v in names), "")

    def problem(self, value):
        if self.options is not None:
            return None if self.names() else "nothing can be chosen"
        if self.box:
            return None
        if not value:
            return None if self.empty is not None else "please answer"
        return self.check(value) if self.check else None


def form(ui, title, fields, answers=None, preview=None, run="Continue"):
    """Returns ANSWERS (a dict, changed in place, so that nothing typed is lost when what follows fails); q in ui.menu is Esc here:
    raises ui.Quit, after a second Esc when something was changed. FIELDS: a list, or a function(answers) that returns one: then
    fields come and go with the answers. PREVIEW(answers): lines under the fields, such as the command, once all answers are right."""
    ui._need(title)
    answers = {} if answers is None else answers
    drawn, fresh, seen, sure, changed = 0, True, set(), False, False   # fresh: the first key replaces the answer
    at, step, focus = 0, 0, ""   # focus: the field's key, as fields come and go above it; None: the line that runs it

    def current():
        for _ in range(9):   # a new field's default can bring another field
            found = fields(answers) if callable(fields) else fields
            new = {f.key: v for f in found for v in [f.start(answers)] if f.key not in answers or answers[f.key] != v}
            if not new:
                break
            answers.update(new)
        return found

    def shown(f):
        value = answers[f.key]
        return ui.sym["on" if value else "off"] if f.box else (", ".join(value) or "none") if f.many else value

    def draw(rows, line, foot):
        nonlocal drawn
        room = max(ui.size()[1] - 2 - len(foot), 1)
        top = max(0, min(line - room // 3, len(rows) - room))   # a window that is too low shows the part around the cursor
        rows = rows[top:top + room] + foot
        ui.write((f"\033[{drawn}A" if drawn else "") + "".join(f"\r{x}\033[K\n" for x in rows) + "\033[J")
        drawn = len(rows)

    ui.write("\n")
    while True:
        opened = None
        with ui.keys() as on:
            while opened is None:
                now = current()
                keys = [f.key for f in now] + [None]
                at = max(0, min((keys.index(focus) if focus in keys else at) + step, len(now)))
                step, focus = 0, keys[at]
                wrong = {f.key: p for f in now for p in [f.problem(answers[f.key])] if p}
                cols = ui.size()[0]
                wide = min(max(ui.width(f.label) for f in now) + 2, cols // 2)
                rows, line = ["  " + ui.paint(ui.cut(title, cols - 3), "bold")], 0
                for i, f in enumerate(now):
                    here, value = i == at, shown(f)
                    line = len(rows) if here else line
                    label = ui.cut(f.label, wide - 2)
                    text = ui.cut(value, cols - wide - 5)
                    if here and not f.box and f.options is None and ui.width(value) > cols - wide - 6:   # the end is where the typing is
                        while ui.width(value) > cols - wide - 7:
                            value = value[1:]
                        text = ui.sym["more"][:1] + value
                    about = f.hint or (dict((o[0], o[1]) for o in f.options).get(answers[f.key], "") if f.options and not f.many else "")
                    if value == "" and f.empty is not None:
                        about = f"empty: {f.empty}"
                    room = cols - wide - ui.width(text) - 7
                    text = ui.paint(text, *(("green",) if f.box and answers[f.key] else ("cyan", "bold") if here else ())) + ("_" if here and not f.box and f.options is None else "")
                    rows.append(f" {ui.paint(ui.sym['bar'], 'cyan') if here else ' '} {label}{' ' * (wide - ui.width(label))}{text}"
                                + (ui.paint("  " + ui.cut(about, room), "dim") if about and room > 3 else ""))
                    if f.key in wrong and (f.key in seen or answers[f.key] or f.options is not None):
                        rows.append("    " + ui.paint(ui.cut(f"{ui.sym['warn']} {wrong[f.key]}", cols - 5), "yellow"))
                if preview and not wrong:
                    rows += [""] + ["  " + ui.paint(ui.cut(x, cols - 3), "dim") for x in preview(answers)]
                here = at == len(now)
                line = len(rows) + 1 if here else line
                rows += ["", f" {ui.paint(ui.sym['bar'], 'cyan') if here else ' '} " + ui.paint(ui.cut(run, cols - 4), *(("cyan", "bold") if here else ()))]
                f = None if here else now[at]
                ways = "Enter " + run if here else "Space change  Enter next" if f.box else "Enter list" + ("" if f.many else "  \u2190\u2192 change" if ui.sym["ok"] == "\u2713" else "  Left/Right change") if f.options is not None else "type  Enter next"
                foot = ["", "  " + (ui.paint(ui.cut("Esc again: leave, any other key: stay", cols - 3), "yellow") if sure else
                                    ui.paint(ui.cut(f"{ui.sym['move']} move  {ways}  Esc quit", cols - 3), "dim"))]
                draw(rows, line, foot)
                key = ui.key(on)
                if key == "again":
                    drawn = 0
                    ui.write("\n")
                    continue
                if key == "eof" or (key == "esc" and (sure or not changed)):
                    ui.write(f"\033[{drawn}A\r\033[J")
                    raise ui.Quit
                sure = key == "esc"
                if key in ("up", "down", "tab") or (key == "enter" and f and (f.options is None or f.key in wrong)):
                    if f:
                        seen.add(f.key)
                    if key != "enter" or f.key not in wrong:
                        step, fresh = -1 if key == "up" else 1, True
                elif key == "enter" and f:
                    opened = f
                elif key == "enter":
                    seen.update(wrong)
                    if not wrong:
                        ui.write(f"\033[{drawn}A\r\033[J  {ui.paint(ui.cut(title, cols - 3), 'bold')}\n")
                        for f in now:
                            label = ui.cut(f.label, wide - 2)
                            text = ("yes" if answers[f.key] else "no") if f.box else shown(f) or f.empty
                            ui.write(f"  {ui.paint(ui.sym['ok'], 'green')} {label}{' ' * (wide - ui.width(label))}{ui.paint(ui.cut(text, cols - wide - 5), 'bold')}\n")
                        ui.answered = False
                        return answers
                    focus, fresh = next(f.key for f in now if f.key in wrong), True
                elif f and f.box:
                    if key in (" ", "left", "right"):
                        answers[f.key], changed = not answers[f.key], True
                elif f and f.options is not None:
                    names = f.names()
                    if not names:
                        continue
                    if key == " ":
                        opened = f
                    elif key in ("left", "right") and not f.many:
                        answers[f.key], changed = names[(names.index(answers[f.key]) + (1 if key == "right" else -1)) % len(names)], True
                elif f and (key == "backspace" or key == "ctrl+u" or len(key) == 1):
                    old = answers[f.key]
                    answers[f.key] = old[:-1] if key == "backspace" else "" if key == "ctrl+u" else key if fresh else old + key
                    fresh, changed = False, True
        # the list takes the place of the form, which is then drawn again
        ui.write(f"\033[{drawn}A\r\033[J")
        drawn, have, names = 0, answers[opened.key], [o[0] for o in opened.options]
        got = ui.pick(opened.label, [(*o[:3], opened.many and o[0] in have) for o in opened.options], opened.many,
                      0 if opened.many else names.index(have), "back")
        if got is not None:
            answers[opened.key] = [names[i] for i in got] if opened.many else names[got]
            step, fresh, changed = 1, True, True

# <<< bash-terminal-progress-ui


def demo():
    import re
    from ui import UI
    ui = UI("form", "shows the form", "nothing is made")

    def fields(a):
        found = [Field("name", "Name", "web", check=lambda v: None if re.fullmatch(r"[a-z0-9-]+", v) else "small letters, digits and -"),
                  Field("os", "System", "debian", [("debian", "13", ""), ("ubuntu", "26.04", ""), ("windows", "", "no image yet")]),
                  Field("net", "Network", "new", [("new", "you choose its name", ""), ("lab", "10.0.0.0/24", ""), ("office", "10.1.0.0/24", "")])]
        if a.get("net") == "new":
            found.append(Field("newnet", "Its name"))
        return found + [Field("tools", "Tools", [], [("git", "", ""), ("docker", "", ""), ("中文名稱", "說明文字", "")], many=True),
                         Field("ssh", "Open ssh", True, hint="port 22"), Field("disk", "Disk", empty="as the image")]
    try:
        form(ui, "New server", fields, {}, lambda a: [f"make-server {a['name']} --os {a['os']} --net {a['newnet'] if a['net'] == 'new' else a['net']}"], "Create")
    except ui.Quit:
        ui.write("\n  Nothing changed.\n")
    except KeyboardInterrupt:
        ui.write("\n")
        raise SystemExit(130)


if __name__ == "__main__":
    demo()
