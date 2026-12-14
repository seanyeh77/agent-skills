#!/usr/bin/env python3
"""Compare a deck with its ledger: what a correct slide must say, written by somebody who has not seen the slide.

    python3 check_facts.py SLIDES_DIR [DECK ...] [--rev REV]        compare (default: every deck that has an OUTLINE or a ledger)
    python3 check_facts.py SLIDES_DIR DECK --text [--only 8,9]      print the words of the slides, to review them without pictures

No browser and no build. FACTS-<deck>.json stands next to OUTLINE-<deck>.md (in SLIDES_DIR or the directory above):

    {"slides": [{"n": 8, "title": "open() 的流程", "items": [
      {"say": "open() checks the permissions", "kind": "check", "must": true, "any": ["permission", "權限"]},
      {"say": "...", "kind": "step", "must": false, "reason": "why the slide may leave it out", "any": ["..."]}]}]}

kind is step, check or failure. An item is covered when one of its `any` strings is in the words of the slide or in its
section of NOTES-<deck>.md (## 第 N 張), whatever the case. Strings of one or two ASCII characters and bare numbers do
not count. Problems: a must item that is not covered, must: false without a reason, a ledger slide that does not exist
or has another title, a process slide that the ledger lacks (see process_slides). Warning: a string that is on more than
a third of the slides. The last line is "N problems"; exit 1 if there are any.

Words: markdown, code, the frontmatter (compare rows, quiz options), strings in the attributes of components, and the
strings and template text of the components themselves. Left out: comments, CSS, classes, chapter, attributes that only
screen readers get, text in pictures and in embedded animations (<MotionCanvas>).
--rev reads slides and NOTES from a git revision; OUTLINE and ledger stay those of the working tree.
Standard library only. new_deck.py --check imports this file for the OUTLINE side.
"""
import argparse
import functools
import html
import json
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

PROCESS_TITLE = '流程|過程|步驟|生命週期'  # a figure with such a title shows a process, also when its steps only appear
MOVING = {'移動', '成長', '數值', '輸入', 'move', 'grow', 'value', 'type'}
KINDS = ('step', 'check', 'failure')
# frontmatter keys and object keys in components whose values are settings, not words
SETTINGS = set('layout class clicks transition theme colorSchema canvasWidth aspectRatio lineNumbers routerMode drawings src '
               'reveal near background fonts css mdc highlighter titleTemplate chapter'.split())
OBJECT_SETTINGS = set('c cls class color fill stroke tone variant arrow at a anchor type id key'.split())
TAG = re.compile(r'''<(/?)([A-Za-z][\w.-]*)((?:\s+(?:[^\s"'<>=]+)(?:\s*=\s*(?:"[^"]*"|'[^']*'|[^\s"'<>]+))?)*)\s*/?>''')
ATTR = re.compile(r'''([^\s"'<>=]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'<>]+)))?''')
SKIP_ATTR = re.compile(r'^(?::|v-bind:)?(class|style|id|key|src|ref|scene|lang|type|is)$|^@|^#|^v-(if|else|else-if|show|slot|on|bind|model|click)\b')


class Tree:
    """Files of the slides directory, of the working tree or of a git revision."""
    def __init__(self, root, rev=None):
        self.root, self.rev = Path(root).resolve(), rev

    def git(self, *args):
        return subprocess.run(['git', '-C', str(self.root), *args], capture_output=True, text=True, encoding='utf-8')

    @functools.lru_cache(maxsize=None)
    def read(self, rel):
        """The text of a file, or None when there is no such file."""
        if not self.rev:
            p = self.root / rel
            return p.read_text(encoding='utf-8') if p.is_file() else None
        r = self.git('show', f'{self.rev}:./{rel}')
        return r.stdout if r.returncode == 0 else None

    def beside(self, name):
        """A planning file: in the slides directory or the one above."""
        return next((t for t in (self.read(name), self.read('../' + name)) if t is not None), None)


# ---------------------------------------------------------------- words

def split_slides(text):
    """[(frontmatter, body)], by the rules of @slidev/parser."""
    lines, out, start, body, i = text.lstrip('﻿').splitlines(), [], 0, 0, 0

    def cut(end):
        nonlocal start, body
        if start != end:
            out.append(('\n'.join(lines[start + 1:body - 1]) if body > start else '', '\n'.join(lines[body:end])))
            start = body = end + 1
    while i < len(lines):
        line = lines[i].rstrip()
        fence = re.match(r'\s*(```+|~~~+)', line)
        if line.startswith('---'):
            cut(i)
            if line[3:4] != '-' and i + 1 < len(lines) and lines[i + 1].strip():
                start = i
                i = next((j for j in range(i + 1, len(lines)) if lines[j].rstrip() == '---'), len(lines))
                body = i + 1
        elif fence:
            i = next((j for j in range(i + 1, len(lines)) if re.fullmatch(r'\s*' + re.escape(fence[1]) + r'+\s*', lines[j])), i)
        i += 1
    if start < len(lines):
        cut(len(lines))
    return out


def strings(code):
    """The string literals of JavaScript, without comments, settings, comparisons and imports."""
    out, i, n = [], 0, len(code)
    while i < n:
        if code.startswith('//', i):
            i = (code.find('\n', i) + 1) or n
        elif code.startswith('/*', i):
            i = (code.find('*/', i) + 2) if code.find('*/', i) > 0 else n
        elif code[i] in '\'"`':
            quote, start, i = code[i], i, i + 1
            while i < n and code[i] != quote:
                i += 2 if code[i] == '\\' else 1
            raw, before = code[start + 1:i], code[max(0, start - 40):start]
            i += 1
            key = re.search(r'(\w+)\s*:\s*$', before)
            if key and key[1] in OBJECT_SETTINGS or re.search(r'(?:[!=]==?|\b(?:from|import|case)|(?:import|useClicks)\()\s*$', before):
                continue
            if quote == '`':
                raw = re.sub(r'\$\{[^}]*\}', ' ', raw)
            raw = re.sub(r'\\u([0-9a-fA-F]{4})', lambda m: chr(int(m[1], 16)), raw)
            out.append(re.sub(r'\\(.)', lambda m: {'n': '\n', 't': ' '}.get(m[1], m[1]), raw, flags=re.S))
        else:
            i += 1
    return out


def flow(value):
    """The parts of [a, 'b, c'] in YAML, or the value itself."""
    value = value.strip()
    if not re.fullmatch(r'\[.*\]|\{.*\}', value):
        return [value.strip('\'"')]
    return [p.strip().strip('\'"') for p in re.findall(r'''(?:"(?:\\.|[^"])*"|'(?:''|[^'])*'|[^,"'\[\]{}])+''', value[1:-1]) if p.strip()]


def frontmatter_words(text):
    out, skip = [], False
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        m = re.match(r'(\s*)(-\s+)?(?:([A-Za-z_]\w*)\s*:(?:\s+|$))?(.*)', line)
        if not m[1] and not m[2]:
            skip = m[3] in SETTINGS
        if skip or m[3] in SETTINGS or m[4].strip() in ('', '|', '>', 'true', 'false'):
            continue
        out += flow(m[4])
    return out


def markup_words(text, tree, seen=()):
    """Words of markdown with components, or of a Vue template."""
    out = []

    def tag(m):
        close, name, attrs = m.groups()
        part = name[0].isupper()
        if name in ('Transition', 'TransitionGroup', 'Teleport'):
            return ''
        vue = part and tree.read(f'components/{name}.vue')
        for a in ATTR.finditer(attrs or ''):
            key, value = a[1], next((v for v in a.groups()[1:] if v is not None), '')
            bare = re.sub(r'^(:|v-bind:)', '', key)
            # a property that the component only hands to aria-label is not on the slide
            if SKIP_ATTR.match(key) or bare.startswith('aria-') or vue and f':aria-label="{bare}"' in vue and not re.search(r'{{\s*' + bare, vue):
                continue
            if not part and bare not in ('v-for', 'v-html', 'v-text'):
                continue  # on an HTML or SVG element the rest is size, position and style
            value = html.unescape(value)
            if key != bare or key.startswith('v-'):
                out.extend(strings(value))
            elif part:
                out.append(value)
        if vue and not close and name not in seen:
            out.extend(vue_words(vue, tree, (*seen, name)))
        return ' ' if part or name in ('br', 'p', 'div', 'li', 'td', 'tr', 'text', 'span') else ''

    def code(m):
        out.append(m[2])
        return ''
    text = re.sub(r'(?ms)^[ \t]*```[^\n]*\n(.*?)^[ \t]*```()[ \t]*$', lambda m: code((m[0], m[0], m[1])), text)
    text = re.sub(r'<!--.*?-->', '', text, flags=re.S)
    text = re.sub(r'(?s)<script\b[^>]*>(.*?)</script>', lambda m: out.extend(strings(m[1])) or '', text)
    text = re.sub(r'(?s)<style\b.*?</style>', '', text)
    text = re.sub(r'(?s){{(.*?)}}', lambda m: out.extend(strings(m[1])) or ' ', text)
    text = re.sub(r'`[^`\n]*`', lambda m: m[0].replace('<', '&lt;').replace('>', '&gt;'), text)
    text = TAG.sub(tag, text)
    for line in text.splitlines():
        if line.strip() and not re.match(r'\s*::[\w-]+::\s*$|#\s', line):
            out.append(html.unescape(line.strip()))
    return out


def vue_words(text, tree, seen):
    script = '\n'.join(re.findall(r'(?s)<script\b[^>]*>(.*?)</script>', text))
    template = re.search(r'(?s)<template>(.*)</template>', text)
    return strings(script) + markup_words(template[1] if template else '', tree, seen)


def norm(text):
    """Lower case, one form of every character, no text tags and markdown marks, single spaces."""
    text = unicodedata.normalize('NFKC', html.unescape(re.sub(r'</?(?:b|i|u|a|p|em|br|div|sub|sup|wbr|span|code|small|strong)\b[^<>]*>', '', text)))
    return re.sub(r'\s+', ' ', re.sub(r'\*\*|`', '', text)).strip().lower()


def slides(tree, deck):
    """The slides of a deck: [{n, file, layout, title, text}], or None when the deck does not exist."""
    out = []

    def walk(rel):
        text = tree.read(rel)
        if text is None:
            raise FileNotFoundError(rel)
        for fm, body in split_slides(text):
            src = re.search(r'(?m)^src:\s*[\'"]?([^\s\'"]+)', fm)
            if src and '#' in src[1]:
                raise ValueError(f'{rel}: src with slide numbers ({src[1]}) is not supported')
            if src:
                walk((Path(rel).parent / src[1]).as_posix() if not src[1].startswith('/') else src[1][1:])
                continue
            if re.search(r'(?m)^(hide|disabled):\s*true', fm):
                continue
            key = lambda k: (re.search(rf'(?m)^{k}:\s*(.+)', fm) or [None, ''])[1].strip().strip('\'"')
            prose = re.sub(r'(?ms)^```.*?^```', '', body)
            title = (re.search(r'(?m)^#\s+(.+)', prose) or [None, key('term') or key('question')])[1].strip()
            words = [t for t in frontmatter_words(fm) + markup_words(body, tree) if norm(t)]
            out.append({'n': len(out) + 1, 'file': rel, 'layout': key('layout') or 'default', 'title': title,
                        'text': list(dict.fromkeys(words))})
    if tree.read(f'{deck}.md') is None:
        return None
    walk(f'{deck}.md')
    return out


def notes_sections(text):
    """{slide number: its section of the NOTES}."""
    parts = re.split(r'(?m)^##\s*第\s*(\d+)\s*張.*$', text or '')
    return {int(n): re.split(r'(?m)^##?\s', body)[0] for n, body in zip(parts[1::2], parts[2::2])}


# ---------------------------------------------------------------- OUTLINE and ledger

def process_slides(outline):
    """{number: title} of the slides about a process: the ones listed in the section 過程頁, and every figure whose title
    names a process or whose 變化 moves something, unless its process column says 不是過程."""
    rows, head = {}, None
    for line in outline.splitlines():
        if not line.lstrip().startswith('|'):
            if rows:
                break
            continue
        cells = [c.strip() for c in line.strip().strip('|').split('|')]
        if head is None:
            head = cells if any('animated' in c.lower() for c in cells) else None
        elif set(''.join(cells)) - set('-: '):
            rows[int(cells[0]) if cells[0].isdigit() else len(rows) + 1] = cells
    column = lambda cells, word: next((cells[i] for i, h in enumerate(head) if word in h and i < len(cells)), '')
    section = re.search(r'(?ms)^## 過程頁\s*$(.*?)(?=^## |\Z)', outline)
    listed = {int(n) for n in re.findall(r'(?m)^(?:[-*]|###)\s*第\s*(\d+)\s*張', section[1] if section else '')}
    found = {}
    for n, cells in rows.items():
        title = cells[1] if len(cells) > 1 else ''
        moves = MOVING & set(re.split(r'[、,，/／;；\s]+', column(cells, '變化').lower()))
        figure = re.search('figure|ProcessStage', column(cells, '版型'), re.I) and (moves or re.search(PROCESS_TITLE, title))
        if n in listed or figure and not column(cells, '跟著的例子').startswith('不是過程'):
            found[n] = title
    return {**{n: '' for n in listed - set(rows)}, **found}


def weak(word):
    return len(word.strip()) < 2 or word.isascii() and len(word.strip()) < 3 or re.fullmatch(r'[-\d.,\s]+', word) is not None


def load_ledger(text):
    """(slides, problems) of a ledger file."""
    try:
        entries = json.loads(text)['slides']
        for e in entries:
            e['n'] + 0, e['title'] + '', [i['say'] + '' for i in e['items']]
    except (ValueError, KeyError, TypeError) as e:
        return [], [f'the ledger cannot be read ({type(e).__name__}: {e}); for its form see the top of check_facts.py']
    problems = []
    for e in entries:
        for i in e['items']:
            at = f'{e["n"]} [{i.get("kind")}] {i["say"]}'
            words = i.get('any')
            if i.get('kind') not in KINDS:
                problems.append(f'{at}: kind must be step, check or failure')
            if not isinstance(i.get('must'), bool):
                problems.append(f'{at}: must is true or false')
            elif not i['must'] and not str(i.get('reason') or '').strip():
                problems.append(f'{at}: must is false without a reason')
            if not isinstance(words, list) or not all(isinstance(w, str) for w in words) or all(weak(w) for w in words):
                problems.append(f'{at}: no usable string in "any" (3 ASCII characters or 2 others at least, not only digits)')
                i['any'] = []
        if not any(i.get('must') is True for i in e['items']):
            problems.append(f'{e["n"]} {e["title"]}: no item with must: true')
    return entries, problems


def compare(tree, deck, files):
    """(problems, warnings, summary) of one deck; files is the tree that holds OUTLINE and ledger."""
    outline, facts = files.beside(f'OUTLINE-{deck}.md') or '', files.beside(f'FACTS-{deck}.json')
    try:
        pages = slides(tree, deck)
    except (OSError, ValueError) as e:
        return [f'{deck}: {e}'], [], ''
    if pages is None:
        return [f'{deck}: there is no {deck}.md'], [], ''
    need = process_slides(outline)
    if facts is None:
        if not need:
            return [], [], f'{deck}: no process slides, no ledger'
        return [f'{deck}: no FACTS-{deck}.json, for process slides {", ".join(map(str, sorted(need)))} (references/process-slide.md)'], [], ''
    entries, problems = load_ledger(facts)
    problems = [f'{deck} {p}' for p in problems]
    if entries or not problems:
        problems += [f'{deck} {n}: a process slide that the ledger lacks: {t}'
                     for n, t in sorted(need.items()) if n not in {e['n'] for e in entries}]
    by_n, sections = {p['n']: p for p in pages}, notes_sections(tree.beside(f'NOTES-{deck}.md'))
    shown = {p['n']: norm('\n'.join(p['text'])) for p in pages}
    said = {n: norm(sections.get(n, '')) for n in shown}
    warnings, total, spoken, waiting = [], 0, 0, 0
    for e in entries:
        page = by_n.get(e['n'])
        if page is None or norm(page['title']) != norm(e['title']):
            now = [p['n'] for p in pages if norm(p['title']) == norm(e['title'])]
            has = f'the deck has "{page["title"]}"' if page else 'no such slide'
            problems.append(f'{deck} {e["n"]}: the ledger says "{e["title"]}", {has}' + (f'; that title is now slide {now[0]}' if len(now) == 1 else ''))
            continue
        for i in e['items']:
            words = [w for w in i['any'] if not weak(w)]
            total += 1
            waiting += i.get('must') is False and str(i.get('reason')).startswith('open')
            on = any(norm(w) in shown[e['n']] for w in words)
            heard = not on and any(norm(w) in said[e['n']] for w in words)
            spoken += heard
            if words and i.get('must') and not on and not heard:
                problems.append(f'{deck} {e["n"]} [{i["kind"]}] {i["say"]}  (looked for: {" | ".join(words)})')
            for w in words:
                n = sum(norm(w) in shown[p] for p in shown)
                if n > 1 and n * 3 > len(shown):
                    warnings.append(f'warning: {deck} {e["n"]} "{w}" is on {n} of {len(shown)} slides, so it proves little: {i["say"]}')
    return problems, warnings, (f'{deck}: {len(entries)} slides and {total} items in the ledger, {spoken} only in the NOTES, '
                                f'{waiting} open, {len(problems)} problems')


def main():
    ap = argparse.ArgumentParser(description=(__doc__ or '').split('\n\n')[0])
    ap.add_argument('slides_dir')
    ap.add_argument('deck', nargs='*')
    ap.add_argument('--rev', help='git revision of the slides and NOTES')
    ap.add_argument('--text', action='store_true', help='print the words of every slide instead')
    ap.add_argument('--only', help='with --text: slide numbers, 8,9')
    a = ap.parse_args()
    tree, files = Tree(a.slides_dir, a.rev), Tree(a.slides_dir)
    if a.rev and tree.git('rev-parse', '-q', '--verify', a.rev + '^{commit}').returncode:
        ap.error(f'no revision {a.rev} in the repository of {tree.root}')
    if a.text:
        only = {int(n) for n in (a.only or '').split(',') if n.strip()}
        for deck in a.deck:
            for s in slides(tree, deck) or ap.error(f'there is no {deck}.md'):
                if not only or s['n'] in only:
                    print(f'## {s["n"]} [{s["layout"]}] {s["title"]}', *('- ' + re.sub(r'\s*\n\s*', ' / ', t.strip()) for t in s['text']), '', sep='\n')
        return 0
    found = {p.stem.split('-', 1)[1] for d in (files.root, files.root.parent) for g in ('OUTLINE-*.md', 'FACTS-*.json') for p in d.glob(g)}
    count = 0
    for deck in a.deck or sorted(found):
        problems, warnings, summary = compare(tree, deck, files)
        count += len(problems)
        print(*problems, *warnings, *[summary] * bool(summary), sep='\n')
    print(f'{count} problems')
    return 1 if count else 0


if __name__ == '__main__':
    sys.exit(main())
