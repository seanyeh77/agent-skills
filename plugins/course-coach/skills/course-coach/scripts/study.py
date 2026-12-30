#!/usr/bin/env python3
"""Study records of courses in plain files, in $STUDY_DIR (default ~/study), one folder for each course.

    study.py new COURSE                  make the folder and its empty files; does nothing to files that exist
    study.py log COURSE < rows.json      results: a JSON list of {unit, score, kind, note, level, date}; only unit and score are needed
    study.py gap COURSE UNIT...          mark untested units as not known yet
    study.py next COURSE [-n 3]          the units to practise now, with their note
    study.py status [COURSE]             every unit with its state, or one line for each course
    study.py check COURSE                mistakes in the files

course.md        materials, how each assessment is run, exam evidence, notes: free text
units.csv        id, chapter, name, objective, level, priority, modes, pages
assessments.csv  name, date, mode, weight, scope (unit ids and chapters, separated by ;, or *)
progress.csv     unit, status, interval, last, score, previous, note: one row for each unit, replaced by every result

No history is kept: no questions, no answers, no list of attempts. note is one line on what to look at next time;
a result without a note clears it. Due dates and weak units are worked out from the row.
--today YYYY-MM-DD works them out for another day. Standard library only.
"""
import argparse, csv, json, os, sys
from datetime import date, timedelta
from pathlib import Path

LEVELS = ['Recall', 'Explain', 'Apply', 'Build', 'Diagnose']
PRIORITY = ['High', 'Medium', 'Low']
KINDS = ['diagnosis', 'practice']
STATES = ['Gap', 'Learning', 'Review']
RESULT = ['unit', 'score', 'kind', 'note', 'level', 'date']
NOTE = 120      # characters
COLUMNS = {'units': 'id chapter name objective level priority modes pages'.split(),
           'assessments': 'name date mode weight scope'.split(),
           'progress': 'unit status interval last score previous note'.split()}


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


def day(text):
    try:
        return bool(date.fromisoformat(text))
    except ValueError:
        return False


def problems(units, assessments, progress):
    found, ids = [], [u['id'] for u in units]
    def wrong(what, ok):
        if not ok:
            found.append(what)
    for u in units:
        wrong(f'units.csv {u["id"] or u["name"]}: the id is empty or there twice', u['id'] and ids.count(u['id']) == 1)
        wrong(f'units.csv {u["id"]}: level {u["level"]!r} is none of {", ".join(LEVELS)}', u['level'] in LEVELS)
        wrong(f'units.csv {u["id"]}: priority {u["priority"]!r} is none of {", ".join(PRIORITY)}', u['priority'] in PRIORITY)
    known = {'*', *ids, *(u['chapter'] for u in units)}
    for a in assessments:
        wrong(f'assessments.csv {a["name"]}: date {a["date"]!r} is not YYYY-MM-DD', not a['date'] or day(a['date']))
        for s in scope(a):
            wrong(f'assessments.csv {a["name"]}: no unit or chapter {s!r}', s in known)
    seen = [p['unit'] for p in progress]
    for p in progress:
        at = f'progress.csv {p["unit"]}'
        wrong(f'{at}: no such unit, or there twice', p['unit'] in ids and seen.count(p['unit']) == 1)
        wrong(f'{at}: status {p["status"]!r} is none of {", ".join(STATES)}', p['status'] in STATES)
        wrong(f'{at}: score {p["score"]!r} or previous {p["previous"]!r} is not 0 to 3', {p['score'], p['previous']} <= {'', '0', '1', '2', '3'})
        wrong(f'{at}: it needs an interval in days and a last date YYYY-MM-DD', p['status'] == 'Gap' or p['interval'].isdecimal() and int(p['interval']) > 0 and day(p['last']))
    return found


def scope(assessment):
    return [s.strip() for s in assessment['scope'].split(';') if s.strip()]


def load(course):
    where = folder(course)
    data = [read(where, n) for n in COLUMNS]
    if found := problems(*data):
        fail('correct these first:\n  ' + '\n  '.join(found))
    return data


def state(unit, progress, assessments, today):
    """One unit now: status, due, last score, weak, note, exam (the next one that covers it)."""
    p = next((p for p in progress if p['unit'] == unit['id']), None)
    exams = sorted((date.fromisoformat(a['date']), a['name']) for a in assessments
                   if a['date'] and date.fromisoformat(a['date']) > today and {'*', unit['id'], unit['chapter']} & set(scope(a)))
    due = date.fromisoformat(p['last']) + timedelta(days=int(p['interval'])) if p and p['status'] != 'Gap' else None
    if due and exams:
        due = min(due, exams[0][0] - timedelta(days=1))
    return {'status': p['status'] if p else 'Untested', 'due': due, 'score': p['score'] if p else '', 'note': p['note'] if p else '',
            'weak': bool(p) and p['score'] in ('0', '1') and p['previous'] in ('0', '1'), 'exam': exams[0] if exams else None}


def result(p, unit, r):
    """The row of a unit after one result."""
    p, score = dict(p), int(r['score'])
    if r['kind'] == 'diagnosis':
        if score >= 2:
            p.update(status='Learning', last=r['date'], interval='3' if LEVELS.index(r['level']) >= LEVELS.index(unit['level']) else '1')
        else:
            p.update(status='Gap', last='', interval='')
    else:
        before = int(p['interval'] or 1)
        days = [1, 2, max(before * 2, 3), max(before * 3, 4)][score]
        p.update(status='Review' if days >= 7 else 'Learning', last=r['date'], interval=str(days), previous=p['score'], score=r['score'])
    return {**p, 'note': r['note']}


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
    parts += [f'last {s["score"]} 分'] if s['score'] else []
    return '  '.join(parts + (['WEAK'] if s['weak'] else []))


def add(course, rows):
    units, assessments, progress = load(course)
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        fail('log reads a JSON list of objects')
    if unknown := sorted({k for r in rows for k in r} - set(RESULT)):
        fail(f'a result has no {", ".join(unknown)}; it has {", ".join(RESULT)}')
    known, now, found = {u['id']: u for u in units}, {p['unit']: p for p in progress}, []
    touched = []
    for n, r in enumerate(rows, 1):
        r = {k: ' '.join(str(v).split()) for k, v in r.items() if v is not None}
        unit = known.get(r.get('unit'))
        r = {'score': '', 'kind': 'practice', 'note': '', 'date': TODAY.isoformat(), 'level': unit['level'] if unit else '', **r}
        bad = [text for text, ok in (
            (f'no unit {r.get("unit", "")!r}', unit),
            (f'score {r["score"]!r} is not 0 to 3', r['score'] in ('0', '1', '2', '3')),
            (f'kind {r["kind"]!r} is none of {", ".join(KINDS)}', r['kind'] in KINDS),
            (f'level {r["level"]!r} is none of {", ".join(LEVELS)}', not unit or r['level'] in LEVELS),
            (f'date {r["date"]!r} is not YYYY-MM-DD', day(r['date'])),
            (f'the note has {len(r["note"])} characters, the limit is {NOTE}: no questions or answers', len(r['note']) <= NOTE)) if not ok]
        old = now.get(r.get('unit')) or {c: '' for c in COLUMNS['progress']}
        if not bad and old['last'] > r['date']:
            bad = [f'{r["unit"]} already has a result of {old["last"]}']
        found += [f'result {n}: {b}' for b in bad]
        if not bad:
            now[r['unit']] = result({**old, 'unit': r['unit']}, unit, r)
            touched.append(r['unit'])
    if found:
        fail('nothing was changed:\n  ' + '\n  '.join(found))
    path = folder(course) / 'progress.csv'
    part = path.with_suffix('.part')
    with part.open('w', encoding='utf-8', newline='') as f:
        out = csv.DictWriter(f, COLUMNS['progress'], lineterminator='\n', extrasaction='ignore')
        out.writeheader()
        out.writerows(now[u['id']] for u in units if u['id'] in now)
    part.replace(path)
    for i in dict.fromkeys(touched):
        print(line(known[i], state(known[i], list(now.values()), assessments, TODAY)))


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
        if done := sorted({p['unit'] for p in load(a.course)[2]} & set(a.unit)):
            fail(f'not untested: {", ".join(done)}')
        return add(a.course, [{'unit': u, 'kind': 'diagnosis', 'score': 0} for u in a.unit])
    if a.do == 'status' and not a.course:
        root = folder('x').parent
        for where in sorted(d for d in root.glob('*') if (d / 'units.csv').exists()):
            units, assessments, progress = load(where.name)
            states = [state(u, progress, assessments, TODAY) for u in units]
            count = '  '.join(f'{n} {sum(s["status"] == n for s in states)}' for n in ('Untested', 'Gap', 'Learning', 'Review'))
            print(f'{where.name}: {len(units)} units  {count}  due {sum(bool(s["due"]) and s["due"] <= TODAY for s in states)}  weak {sum(s["weak"] for s in states)}')
        return None
    units, assessments, progress = load(a.course)
    if a.do == 'check':
        return print(f'{len(units)} units, {len(assessments)} assessments, {len(progress)} units with progress: no mistakes')
    rows = [(u, state(u, progress, assessments, TODAY)) for u in units]
    if a.do == 'status':
        return print('\n'.join(line(*r) for r in rows))
    for u, s in order(rows, TODAY)[:a.n]:
        print(line(u, s))
        print(f'    objective: {u["objective"]}  modes: {u["modes"]}  pages: {u["pages"]}')
        if s['note']:
            print(f'    note: {s["note"]}')


if __name__ == '__main__':
    main()
