#!/usr/bin/env python3
"""Study records of courses in plain files, in $STUDY_DIR (default ~/study), one folder for each course.

    study.py new COURSE                  make the folder and its empty files; does nothing to files that exist
    study.py log COURSE < rows.json      add attempts: a JSON list of objects with the columns of attempts.csv
    study.py gap COURSE UNIT...          mark untested units as not known yet
    study.py next COURSE [-n 3]          the units to practise now, with their last question and feedback
    study.py status [COURSE]             every unit with its state, or one line for each course
    study.py check COURSE                mistakes in the files

course.md        materials, how each assessment is run, exam evidence, notes: free text
units.csv        id, chapter, name, objective, level, priority, modes, pages
assessments.csv  name, date, mode, weight, scope (unit ids and chapters, separated by ;, or *)
attempts.csv     date, unit, kind, mode, level, score, hints, minutes, counted, question, mistakes, feedback

States and intervals are worked out from attempts.csv each time and stored nowhere, so correcting a row corrects them.
--today YYYY-MM-DD works them out for another day. Standard library only.
"""
import argparse, csv, json, os, sys
from datetime import date, timedelta
from pathlib import Path

LEVELS = ['Recall', 'Explain', 'Apply', 'Build', 'Diagnose']
PRIORITY = ['High', 'Medium', 'Low']
KINDS = ['diagnosis', 'gap', 'practice', 'mock']
COLUMNS = {'units': 'id chapter name objective level priority modes pages'.split(),
           'assessments': 'name date mode weight scope'.split(),
           'attempts': 'date unit kind mode level score hints minutes counted question mistakes feedback'.split()}


def fail(text):
    sys.exit(f'study.py: {text}')


def folder(course):
    root = Path(os.environ.get('STUDY_DIR') or Path.home() / 'study')
    if not course or course in ('.', '..') or '/' in course or '\\' in course:
        fail(f'not a course name: {course!r}')
    return root / course


def read(where, name):
    path = where / f'{name}.csv'
    try:
        with path.open(encoding='utf-8-sig', newline='') as f:
            rows = csv.DictReader(f)
            if missing := [c for c in COLUMNS[name] if c not in (rows.fieldnames or [])]:
                fail(f'{path} has no column {", ".join(missing)}')
            return [{k: (v or '').strip() for k, v in r.items() if k} for r in rows]
    except FileNotFoundError:
        fail(f'{path} does not exist; start with: study.py new {where.name}')


def problems(units, assessments, attempts):
    found, ids = [], [u['id'] for u in units]
    def wrong(what, ok):
        if not ok:
            found.append(what)
    def day(text):
        try:
            return bool(date.fromisoformat(text))
        except ValueError:
            return False
    for u in units:
        wrong(f'units.csv {u["id"] or u["name"]}: the id is empty or there twice', u['id'] and ids.count(u['id']) == 1)
        wrong(f'units.csv {u["id"]}: level {u["level"]!r} is none of {", ".join(LEVELS)}', u['level'] in LEVELS)
        wrong(f'units.csv {u["id"]}: priority {u["priority"]!r} is none of {", ".join(PRIORITY)}', u['priority'] in PRIORITY)
    known = {'*', *ids, *(u['chapter'] for u in units)}
    for a in assessments:
        wrong(f'assessments.csv {a["name"]}: date {a["date"]!r} is not YYYY-MM-DD', not a['date'] or day(a['date']))
        for s in scope(a):
            wrong(f'assessments.csv {a["name"]}: no unit or chapter {s!r}', s in known)
    for n, a in enumerate(attempts, 2):
        at = f'attempts.csv row {n}'
        wrong(f'{at}: date {a["date"]!r} is not YYYY-MM-DD', day(a['date']))
        wrong(f'{at}: no unit {a["unit"]!r}', a['unit'] in ids)
        wrong(f'{at}: kind {a["kind"]!r} is none of {", ".join(KINDS)}', a['kind'] in KINDS)
        wrong(f'{at}: score {a["score"]!r} is not 0 to 3', a['score'] in ('0', '1', '2', '3'))
        wrong(f'{at}: level {a["level"]!r} is none of {", ".join(LEVELS)}', a['level'] in LEVELS)
        wrong(f'{at}: counted {a["counted"]!r} is not yes or no', a['counted'] in ('yes', 'no'))
        wrong(f'{at}: a diagnosis is never counted', a['kind'] != 'diagnosis' or a['counted'] == 'no')
    return found


def scope(assessment):
    return [s.strip() for s in assessment['scope'].split(';') if s.strip()]


def load(course):
    where = folder(course)
    data = [read(where, n) for n in COLUMNS]
    if found := problems(*data):
        fail('correct these first:\n  ' + '\n  '.join(found))
    return data


def state(unit, attempts, assessments, today):
    """What the attempts say about one unit: status, interval, due, last score, weak, exam (the next one that covers it)."""
    status, interval, last, counted = 'Untested', None, None, []
    for a in sorted((a for a in attempts if a['unit'] == unit['id']), key=lambda a: a['date']):      # stable: a day keeps its order
        score, when = int(a['score']), date.fromisoformat(a['date'])
        if a['kind'] == 'diagnosis':
            if score >= 2:
                status, last = 'Learning', when
                interval = 3 if LEVELS.index(a['level']) >= LEVELS.index(unit['level']) else 1
            else:
                status, interval, last = 'Gap', None, None
        elif a['counted'] == 'yes':
            before = interval or 1
            interval = [1, 2, max(before * 2, 3), max(before * 3, 4)][score]
            status, last = 'Review' if interval >= 7 else 'Learning', when
            counted.append(score)
    exams = sorted((date.fromisoformat(a['date']), a['name']) for a in assessments
                   if a['date'] and date.fromisoformat(a['date']) > today and {'*', unit['id'], unit['chapter']} & set(scope(a)))
    due = last and last + timedelta(days=interval)
    if due and exams:
        due = min(due, exams[0][0] - timedelta(days=1))
    return {'status': status, 'interval': interval, 'due': due, 'score': counted[-1] if counted else None,
            'weak': len(counted) > 1 and max(counted[-2:]) <= 1, 'exam': exams[0] if exams else None}


def order(rows, today):
    """Learning and Review only: due (priority, then the longest overdue), weak, High for the nearest exam, the rest."""
    nearest = min((s['exam'] for _, s in rows if s['exam']), default=None)
    def key(row):
        u, s = row
        group = 0 if s['due'] <= today else 1 if s['weak'] else 2 if u['priority'] == 'High' and nearest and s['exam'] == nearest else 3
        return group, PRIORITY.index(u['priority']), s['due']
    return sorted((r for r in rows if r[1]['status'] in ('Learning', 'Review')), key=key)


def line(u, s):
    parts = [u['id'], s['status'], u['priority'], u['level'], u['name']]
    parts += [f'due {s["due"]}'] if s['due'] else []
    parts += [f'last {s["score"]} 分'] if s['score'] is not None else []
    return '  '.join(parts + (['WEAK'] if s['weak'] else []))


def add(course, rows):
    units, assessments, attempts = load(course)
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        fail('log reads a JSON list of objects')
    if unknown := sorted({k for r in rows for k in r} - set(COLUMNS['attempts'])):
        fail(f'attempts.csv has no column {", ".join(unknown)}')
    level = {u['id']: u['level'] for u in units}
    new = []
    for r in rows:
        r = {k: '' if v is None else str(v).strip() for k, v in r.items()}
        r.setdefault('date', TODAY.isoformat())
        r.setdefault('level', level.get(r.get('unit'), ''))
        r.setdefault('counted', 'no' if r.get('kind') == 'diagnosis' else 'yes')
        new.append({c: r.get(c, '') for c in COLUMNS['attempts']})
    if found := problems(units, assessments, attempts + new):
        fail('nothing was added:\n  ' + '\n  '.join(found))
    path = folder(course) / 'attempts.csv'
    text = path.read_bytes()
    with path.open('a', encoding='utf-8', newline='') as f:
        if text and not text.endswith(b'\n'):
            f.write('\n')
        with_columns = next(csv.reader([text.decode('utf-8-sig').splitlines()[0]]))
        csv.DictWriter(f, with_columns, restval='', lineterminator='\n').writerows(new)
    for i in dict.fromkeys(r['unit'] for r in new):
        u = next(u for u in units if u['id'] == i)
        print(line(u, state(u, attempts + new, assessments, TODAY)))


def main():
    global TODAY
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--today', type=date.fromisoformat, default=date.today())
    sub = ap.add_subparsers(dest='do', required=True)
    for name in ('new', 'log', 'check'):
        sub.add_parser(name).add_argument('course')
    p = sub.add_parser('gap'); p.add_argument('course'); p.add_argument('unit', nargs='+')
    p = sub.add_parser('next'); p.add_argument('course'); p.add_argument('-n', type=int, default=3)
    sub.add_parser('status').add_argument('course', nargs='?')
    a = ap.parse_args()
    TODAY = a.today
    if a.do == 'new':
        where = folder(a.course)
        where.mkdir(parents=True, exist_ok=True)
        for name, columns in COLUMNS.items():
            if not (where / f'{name}.csv').exists():
                (where / f'{name}.csv').write_text(','.join(columns) + '\n', encoding='utf-8')
        if not (where / 'course.md').exists():
            (where / 'course.md').write_text(f'# {a.course}\n\n## 教材\n\n## 評量方式與限制\n\n## 考試證據\n\n## 備註\n', encoding='utf-8')
        return print(where)
    if a.do == 'log':
        try:
            return add(a.course, json.load(sys.stdin))
        except json.JSONDecodeError as e:
            fail(f'log reads a JSON list of objects: {e}')
    if a.do == 'gap':
        return add(a.course, [{'unit': u, 'kind': 'diagnosis', 'score': 0, 'question': '(not covered by the diagnosis)'} for u in a.unit])
    if a.do == 'status' and not a.course:
        root = folder('x').parent
        for where in sorted(d for d in root.glob('*') if (d / 'units.csv').exists()):
            units, assessments, attempts = load(where.name)
            states = [state(u, attempts, assessments, TODAY) for u in units]
            count = '  '.join(f'{n} {sum(s["status"] == n for s in states)}' for n in ('Untested', 'Gap', 'Learning', 'Review'))
            print(f'{where.name}: {len(units)} units  {count}  due {sum(bool(s["due"]) and s["due"] <= TODAY for s in states)}  weak {sum(s["weak"] for s in states)}')
        return None
    units, assessments, attempts = load(a.course)
    if a.do == 'check':
        return print(f'{len(units)} units, {len(assessments)} assessments, {len(attempts)} attempts: no mistakes')
    rows = [(u, state(u, attempts, assessments, TODAY)) for u in units]
    if a.do == 'status':
        return print('\n'.join(line(*r) for r in rows))
    for u, s in order(rows, TODAY)[:a.n]:
        print(line(u, s))
        print(f'    objective: {u["objective"]}  modes: {u["modes"]}  pages: {u["pages"]}')
        before = [x for x in attempts if x['unit'] == u['id']]
        for x in before[-2:]:
            print(f'    {x["date"]} {x["kind"]} {x["score"]} 分: {x["question"]}' + (f'  feedback: {x["feedback"]}' if x['feedback'] else ''))


if __name__ == '__main__':
    main()
