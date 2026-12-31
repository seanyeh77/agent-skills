#!/usr/bin/env python3
"""Check a .pptx file against the pptx-decks skill rules, from its XML. Standard library only.

    python3 check_pptx.py deck.pptx [--json]

Reports:
  file         a part that is not well-formed XML, or a relationship to a part that does not exist
  trigger      an effect that plays by itself: After Previous, or a step that does not start On Click
  effect       anything but an entrance effect or a motion path (exit, emphasis, media)
  time         a click step longer than 1 s, delays included, or a slide transition longer than 0.5 s
  path         a motion path PowerPoint does not run or repairs: rCtr that is no integer, a fade and a path of one
               shape in the same grpId, or no p:bldP for an animated shape with text
  target       an animation of a shape that is not on the slide
  morph        a Morph transition without a Fade fallback, or with no !! name shared with the slide before
  zoom         a Summary Zoom (use one Section Zoom per chapter)
  section      sections that miss a slide or hold one twice, or a Section Zoom to a section that does not exist
  contrast     text below 4.5:1 against its fill (the shape or cell, what lies beneath it, or the slide background)
  decor        shadow, glow, gradient or rounded corner on a slide
  symbol       emoji, circled number or check mark in the text
  wording      a cell or text that says 同上, 同左 or 兩者相同: write it out, or merge the cells
  title        title with a question mark (title placeholders only)
  contrast-bg  (warning) text over a picture, or in a color this script cannot work out: look at it
  notes        (warning) speaker notes in the file, unless the user asked for them
  picture      (warning) a slide that is one picture without text: nothing on it can be checked or edited

Not checked: whether a step carries one idea, frames and crops on screenshots, the size of text inside pictures, the
XML schema, and how PowerPoint plays the file.

Warnings do not fail the deck. The last line is always the count.
Exit code 0: no problems. 1: problems found. 2: the file could not be checked.
"""
import argparse
import json
import posixpath
import re
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

A = '{http://schemas.openxmlformats.org/drawingml/2006/main}'
P = '{http://schemas.openxmlformats.org/presentationml/2006/main}'
R = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
REL = '{http://schemas.openxmlformats.org/package/2006/relationships}'
MC = '{http://schemas.openxmlformats.org/markup-compatibility/2006}'
P14 = '{http://schemas.microsoft.com/office/powerpoint/2010/main}'
WARNINGS = {'contrast-bg', 'picture', 'notes'}
STEP_MS, TRANSITION_MS = 1000, 500
SYMBOLS = re.compile('[①-⓿❶-➓✅✓✔✗✘\U0001f300-\U0001faff]')
SAME = re.compile(r'[（(]?(同(上|下|左|右|前)(一?[列行格欄])?|兩者相同|〃|ditto|same as (above|left|before))([\s，,。.、；;：:（()）]|$)', re.I)
REFERENCES_URL = 'https://github.com/seanyeh77/agent-skills/blob/main/plugins/teaching-materials-style/skills/pptx-decks/references/'


def local(el):
    return el.tag.rsplit('}', 1)[-1] if isinstance(el.tag, str) else ''


class Deck:
    """The parts of the file that the checks need."""

    def __init__(self, path):
        self.zip = zipfile.ZipFile(path)
        self.names = set(self.zip.namelist())
        self.bad = []
        self.cache = {}
        self.pres = self.part('ppt/presentation.xml')
        if self.pres is None:
            raise ValueError('no ppt/presentation.xml: not a PowerPoint file')
        rels = self.rels('ppt/presentation.xml')
        ids = [(s.get('id'), s.get(R + 'id')) for s in self.pres.iter(P + 'sldId')]
        self.slides = [(i, rels[r][1]) for i, r in ids if r in rels]
        size = self.pres.find(P + 'sldSz')
        self.size = (int(size.get('cx')), int(size.get('cy'))) if size is not None else (12192000, 6858000)

    def part(self, name):
        if name not in self.cache:
            self.cache[name] = None
            if name in self.names:
                try:
                    data = self.zip.read(name)
                    if b'<!DOCTYPE' in data:  # never in a .pptx; entities could blow up the parser
                        raise ET.ParseError('it has a DOCTYPE')
                    self.cache[name] = ET.fromstring(data)
                except ET.ParseError as e:
                    self.bad.append((name, f'not well-formed: {e}'))
        return self.cache[name]

    def rels(self, name):
        """{id: (type, part name)} of the internal relationships of a part."""
        folder, base = posixpath.split(name)
        root = self.part(f'{folder}/_rels/{base}.rels')
        out = {}
        for r in root.iter(REL + 'Relationship') if root is not None else ():
            if r.get('TargetMode') != 'External':
                t = r.get('Target', '')
                full = t.lstrip('/') if t.startswith('/') else posixpath.normpath(posixpath.join(folder, t))
                out[r.get('Id')] = (r.get('Type', '').rsplit('/', 1)[-1], full)
        return out

    def related(self, name, kind):
        return next((t for k, t in self.rels(name).values() if k == kind), None)


# ---------------------------------------------------------------- colors

class Colors:
    """Theme colors of one slide: scheme name to (r, g, b)."""

    def __init__(self, deck, slide):
        self.layout = deck.related(slide, 'slideLayout')
        self.master = deck.related(self.layout, 'slideMaster') if self.layout else None
        theme = deck.part(deck.related(self.master, 'theme')) if self.master and deck.related(self.master, 'theme') else None
        self.scheme = {}
        for el in theme.iter(A + 'clrScheme') if theme is not None else ():
            for c in el:
                v = c[0].get('lastClr') or c[0].get('val') if len(c) else None
                if v and re.fullmatch('[0-9A-Fa-f]{6}', v):
                    self.scheme[local(c)] = rgb(v)
        master = deck.part(self.master) if self.master else None
        m = master.find(P + 'clrMap') if master is not None else None
        override = None
        for name in (slide, self.layout):
            root = deck.part(name) if name else None
            override = override if override is not None or root is None else root.find(f'{P}clrMapOvr/{A}overrideClrMapping')
        m = override if override is not None else m
        for k, v in (m.attrib.items() if m is not None else ()):
            if v in self.scheme:
                self.scheme[k] = self.scheme[v]

    def of(self, parent):
        """Color of the a:srgbClr or a:schemeClr inside parent as (r, g, b, alpha), or None."""
        for c in parent if parent is not None else ():
            kind, v = local(c), c.get('val', '')
            if kind == 'srgbClr' and re.fullmatch('[0-9A-Fa-f]{6}', v):
                base = rgb(v)
            elif kind == 'schemeClr' and v in self.scheme:
                base = self.scheme[v]
            elif kind == 'sysClr' and c.get('lastClr'):
                base = rgb(c.get('lastClr'))
            else:
                continue
            alpha = 1.0
            for mod in c:
                n, amount = local(mod), mod.get('val', '')
                if not re.fullmatch(r'-?\d+', amount):
                    return None
                amount = int(amount) / 100000
                if n == 'alpha':
                    alpha = amount
                elif n == 'lumMod':
                    base = lum(base, amount, 0)
                elif n == 'lumOff':
                    base = lum(base, 1, amount)
                else:
                    return None
            return (base[0], base[1], base[2], alpha)
        return None


def rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def lum(c, mod, off):
    import colorsys
    h, l, s = colorsys.rgb_to_hls(*(x / 255 for x in c))
    return tuple(round(x * 255) for x in colorsys.hls_to_rgb(h, min(1, max(0, l * mod + off)), s))


def over(top, under):
    a = top[3]
    return tuple(top[i] * a + under[i] * (1 - a) for i in range(3))


def ratio(a, b):
    def luminance(c):
        v = [x / 255 for x in c[:3]]
        v = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in v]
        return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


UNKNOWN = 'unknown'  # a picture, a gradient, or a color that cannot be worked out


def fill_of(props, colors):
    """None: no fill of its own. UNKNOWN, or (r, g, b, alpha)."""
    for c in props if props is not None else ():
        k = local(c)
        if k == 'noFill':
            return None
        if k == 'solidFill':
            return colors.of(c) or UNKNOWN
        if k in ('gradFill', 'blipFill', 'pattFill', 'grpFill'):
            return UNKNOWN
    return None


# ---------------------------------------------------------------- shapes

class Shape:
    def __init__(self, el, box, fill):
        self.el, self.box, self.fill = el, box, fill


def box_of(xfrm, t):
    off, ext = (xfrm.find(A + 'off'), xfrm.find(A + 'ext')) if xfrm is not None else (None, None)
    if off is None or ext is None:
        return None
    x, y, w, h = int(off.get('x')), int(off.get('y')), int(ext.get('cx')), int(ext.get('cy'))
    sx, sy, dx, dy = t
    return (x * sx + dx, y * sy + dy, (x + w) * sx + dx, (y + h) * sy + dy)


def shapes(tree, colors, t=(1, 1, 0, 0)):
    """Every shape of a slide in drawing order, with its box on the slide and its fill."""
    out = []
    for el in tree:
        kind = local(el)
        if kind == 'AlternateContent':
            choice = el.find(MC + 'Choice')
            out += shapes(choice, colors, t) if choice is not None else []
        elif kind == 'grpSp':
            x = el.find(f'{P}grpSpPr/{A}xfrm')
            inner = t
            if x is not None and x.find(A + 'chExt') is not None and x.find(A + 'ext') is not None:
                ext, ch = x.find(A + 'ext'), x.find(A + 'chExt')
                off, cho = x.find(A + 'off'), x.find(A + 'chOff')
                sx = int(ext.get('cx')) / (int(ch.get('cx')) or 1)
                sy = int(ext.get('cy')) / (int(ch.get('cy')) or 1)
                dx, dy = int(off.get('x')) - int(cho.get('x')) * sx, int(off.get('y')) - int(cho.get('y')) * sy
                inner = (t[0] * sx, t[1] * sy, t[0] * dx + t[2], t[1] * dy + t[3])
            out += shapes(el, colors, inner)
        elif kind in ('sp', 'cxnSp'):
            pr = el.find(P + 'spPr')
            fill = fill_of(pr, colors)
            style = el.find(f'{P}style/{A}fillRef')
            if fill is None and style is not None and style.get('idx') != '0' and (pr is None or pr.find(A + 'noFill') is None):
                fill = colors.of(style) or UNKNOWN
            out.append(Shape(el, box_of(pr.find(A + 'xfrm') if pr is not None else None, t), fill))
        elif kind == 'pic':
            out.append(Shape(el, box_of(el.find(f'{P}spPr/{A}xfrm'), t), UNKNOWN))
        elif kind == 'graphicFrame':
            out.append(Shape(el, box_of(el.find(P + 'xfrm'), t), None))
    return out


def backdrop(deck, slide, colors):
    for name in (slide, colors.layout, colors.master):
        root = deck.part(name) if name else None
        bg = root.find(f'{P}cSld/{P}bg') if root is not None else None
        if bg is not None:
            pr = bg.find(P + 'bgPr')
            c = fill_of(pr, colors) if pr is not None else colors.of(bg.find(P + 'bgRef'))
            return c if c is not None else UNKNOWN
    return (255, 255, 255, 1.0)


def beneath(all_shapes, i, page):
    """The color behind shape i: fills of the shapes drawn before it that hold its centre, over the page."""
    box = all_shapes[i].box
    if box is None or page == UNKNOWN:
        return UNKNOWN
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    color = page[:3]
    for s in all_shapes[:i]:
        b = s.box
        if s.fill is None or b is None:
            continue
        if b[0] <= cx <= b[2] and b[1] <= cy <= b[3]:
            color = UNKNOWN if s.fill == UNKNOWN else over(s.fill, color) if color != UNKNOWN else (
                s.fill[:3] if s.fill[3] == 1 else UNKNOWN)
    return color


def runs(body):
    """(text, run properties, list of fallback property elements) of every run of text."""
    for p in body.iter(A + 'p'):
        level = int(p.find(A + 'pPr').get('lvl', 0)) if p.find(A + 'pPr') is not None else 0
        style = body.find(f'{A}lstStyle/{A}lvl{level + 1}pPr/{A}defRPr')
        for r in p:
            if local(r) in ('r', 'fld'):
                text = ''.join(t.text or '' for t in r.iter(A + 't'))
                if text.strip():
                    yield text.strip(), r.find(A + 'rPr'), style


def check_text(sl, body, under, colors, plain, add):
    for p in body.iter(A + 'p'):
        text = ''.join(t.text or '' for t in p.iter(A + 't')).strip()
        if SAME.match(text):
            add(sl, 'wording', 'write it out, or merge the cells', text[:40])
    for text, pr, style in runs(body):
        short = text[:40]
        if SYMBOLS.search(text):
            add(sl, 'symbol', SYMBOLS.search(text)[0], short)
        fills = [x.find(A + 'solidFill') for x in (pr, style) if x is not None]
        fills = [f for f in fills if f is not None]
        if pr is not None and any(local(c) in ('gradFill', 'blipFill', 'pattFill') for c in pr):
            color = None
        elif fills:
            color = colors.of(fills[0])
        else:
            color = (*colors.scheme['tx1'], 1.0) if plain and 'tx1' in colors.scheme else None
        if color is None or under == UNKNOWN:
            add(sl, 'contrast-bg', 'color not known' if color is None else 'over a picture, gradient or unknown fill', short)
            continue
        r = ratio(over(color, under), under)
        if r < 4.495:
            add(sl, 'contrast', f'{r:.2f}:1', short)


def check_shapes(deck, n, slide, root, add):
    colors = Colors(deck, slide)
    tree = root.find(f'{P}cSld/{P}spTree')
    if tree is None:
        return
    every = []  # what the master and the layout draw lies under the slide; their placeholders do not show
    for name in (colors.master, colors.layout):
        base = deck.part(name) if name else None
        under = base.find(f'{P}cSld/{P}spTree') if base is not None else None
        every += [s for s in (shapes(under, colors) if under is not None else ()) if next(s.el.iter(P + 'ph'), None) is None]
    first = len(every)
    every += shapes(tree, colors)
    page = backdrop(deck, slide, colors)
    text_found = False
    for i, s in enumerate(every):
        if i < first:
            continue
        ph = s.el.find(f'{P}nvSpPr/{P}nvPr/{P}ph')
        under = beneath(every, i, page)
        if s.fill is not None and s.fill != UNKNOWN:
            under = over(s.fill, under) if under != UNKNOWN else s.fill[:3] if s.fill[3] == 1 else UNKNOWN
        elif s.fill == UNKNOWN:
            under = UNKNOWN
        body = s.el.find(P + 'txBody')
        if body is not None:
            text = ''.join(t.text or '' for t in body.iter(A + 't')).strip()
            text_found |= bool(text)
            styled = s.el.find(f'{P}style/{A}fontRef') is not None
            check_text(n, body, under, colors, ph is None and not styled, add)
            if ph is not None and ph.get('type') in ('title', 'ctrTitle') and re.search('[?？]', text):
                add(n, 'title', 'question mark', text[:40])
        for cell in s.el.iter(A + 'tc'):
            own = fill_of(cell.find(A + 'tcPr'), colors)
            style = next(s.el.iter(A + 'tableStyleId'), None) is not None
            behind = under if own is None and not style else UNKNOWN if own in (None, UNKNOWN) else (
                over(own, under) if under != UNKNOWN else own[:3] if own[3] == 1 else UNKNOWN)
            if cell.find(A + 'txBody') is not None:
                text_found |= any((t.text or '').strip() for t in cell.iter(A + 't'))
                check_text(n, cell.find(A + 'txBody'), behind, colors, not style, add)
        for pr in s.el.iter(P + 'spPr'):
            name = next((c.get('name', '') for c in s.el.iter(P + 'cNvPr')), '')
            for c in pr.iter():
                k = local(c)
                if k in ('outerShdw', 'innerShdw', 'prstShdw', 'glow', 'gradFill'):
                    add(n, 'decor', {'glow': 'glow', 'gradFill': 'gradient'}.get(k, 'shadow'), name)
            geom = pr.find(A + 'prstGeom')
            if geom is not None and re.fullmatch(r'(flowChartAlternateProcess|(round|snipRound).*Rect)', geom.get('prst', '')):
                adjust = geom.find(f'{A}avLst/{A}gd')
                if adjust is None or not re.fullmatch(r'val 0', adjust.get('fmla', '')):
                    add(n, 'decor', 'rounded corner', name)
    w, h = deck.size
    for s in every[first:]:
        if local(s.el) == 'pic' and not text_found and s.box and (s.box[2] - s.box[0]) * (s.box[3] - s.box[1]) > 0.9 * w * h:
            add(n, 'picture', 'the slide is one picture', '')
            break


# ---------------------------------------------------------------- animation

def own_delay(ctn):
    conds = ctn.findall(f'{P}stCondLst/{P}cond')
    d = conds[0].get('delay', '0') if conds else '0'
    return int(d) if d.lstrip('-').isdigit() else 0


def length(node):
    """Milliseconds from the start of this time node to its end, its delay included."""
    ctn = node if local(node) == 'cTn' else next(node.iter(P + 'cTn'), None)
    if ctn is None:
        return 0
    kids = ctn.find(P + 'childTnLst')
    end = max((length(k) for k in kids), default=0) if kids is not None else 0
    dur, repeat = ctn.get('dur', ''), ctn.get('repeatCount', '1000')
    own = int(dur) if dur.isdigit() else 0
    times = int(repeat) / 1000 if repeat.isdigit() else 1000 if repeat == 'indefinite' else 1
    return own_delay(ctn) + max(end, own) * times * (2 if ctn.get('autoRev') in ('1', 'true') else 1)


def check_timing(n, root, add):
    timing = root.find(P + 'timing')
    if timing is None:
        return
    ids = {}
    for el in root.iter():
        if local(el) in ('sp', 'pic', 'graphicFrame', 'grpSp', 'cxnSp', 'contentPart'):
            c = next(el.iter(P + 'cNvPr'), None)
            if c is not None:
                ids.setdefault(c.get('id'), (el, c.get('name', '')))

    def name(i):
        return ids[i][1] if i in ids else f'shape {i}'

    builds = {(b.get('spid'), b.get('grpId', '0')) for b in timing.iter(P + 'bldP')}
    missing = {t.get('spid') for t in timing.iter(P + 'spTgt')} - set(ids)
    for i in sorted(missing, key=str):
        add(n, 'target', f'no shape with id {i}', '')
    groups = {}
    main = next((c for c in timing.iter(P + 'cTn') if c.get('nodeType') == 'mainSeq'), None)
    steps = main.find(P + 'childTnLst') if main is not None else None
    for k, step in enumerate(steps if steps is not None else (), 1):
        effects = [c for c in step.iter(P + 'cTn') if c.get('presetClass')]
        if not effects:
            continue
        if effects[0].get('nodeType') != 'clickEffect':
            add(n, 'trigger', f'step {k} does not start On Click', '')
        for e in effects:
            target = next((t.get('spid') for t in e.iter(P + 'spTgt')), None)
            kind = e.get('presetClass')
            if e.get('nodeType') == 'afterEffect' and e is not effects[0]:
                add(n, 'trigger', f'step {k} After Previous', name(target))
            if kind not in ('entr', 'path'):
                add(n, 'effect', {'emph': 'emphasis', 'mediacall': 'media'}.get(kind, kind), name(target))
            groups.setdefault(target, set()).add((kind, e.get('grpId', '0')))
            for c in e.iter(P + 'rCtr'):
                if not all(re.fullmatch(r'-?\d+', c.get(a, '0')) for a in 'xy'):
                    add(n, 'path', f'rCtr is no integer: x={c.get("x")} y={c.get("y")}', name(target))
        ms = length(step)
        if ms > STEP_MS:
            add(n, 'time', f'step {k} takes {ms / 1000:g} s', '')
    for target, used in groups.items():
        el = ids.get(target, (None,))[0]
        if el is None or local(el) != 'sp':
            continue  # PowerPoint writes no grpId for pictures, groups and lines
        paths = {g for k, g in used if k == 'path'}
        if paths & {g for k, g in used if k == 'entr'}:
            add(n, 'path', 'fade and motion path share one grpId', name(target))
        if paths and el.find(P + 'txBody') is not None:
            for g in sorted({g for _, g in used} - {g for s, g in builds if s == target}):
                add(n, 'path', f'no bldP for grpId {g}', name(target))


def check_transition(n, root, before, add):
    seen = False
    for t in root.iter(P + 'transition'):
        dur = t.get(P14 + 'dur', '')
        if not seen and dur.isdigit() and int(dur) > TRANSITION_MS:
            add(n, 'time', f'transition takes {int(dur) / 1000:g} s', '')
            seen = True
    for alt in root.iter(MC + 'AlternateContent'):
        choice, fallback = alt.find(MC + 'Choice'), alt.find(MC + 'Fallback')
        if choice is None or not any(local(x) == 'morph' for x in choice.iter()):
            continue
        if fallback is None or not any(local(x) == 'fade' for x in fallback.iter()):
            add(n, 'morph', 'no Fade fallback', '')
        here = {c.get('name') for c in root.iter(P + 'cNvPr') if c.get('name', '').startswith('!!')}
        if not here & before:
            add(n, 'morph', 'no !! name in common with the slide before', '')


# ---------------------------------------------------------------- whole file

def check(path):
    deck = Deck(path)
    found = []

    def add(slide, kind, detail, text):
        item = (slide, kind, detail, ' '.join(text.split()))
        if item not in found:
            found.append(item)

    for name in sorted(deck.names):
        if name.endswith(('.xml', '.rels')):
            deck.part(name)
        if name.endswith('.rels'):
            folder, base = posixpath.split(name)
            owner = posixpath.join(posixpath.dirname(folder), base[:-5])
            for _, target in deck.rels(owner).values():
                if target not in deck.names and not target.startswith('#'):
                    add(0, 'file', f'{owner} points to a missing part', target)
    sections = [(s.get('id'), [i.get('id') for i in s.iter(P14 + 'sldId')]) for s in deck.pres.iter(P14 + 'section')]
    if sections:
        order, real = [i for _, ids in sections for i in ids], [i for i, _ in deck.slides]
        if order != real:
            for k, i in enumerate(real, 1):
                if order.count(i) != 1:
                    add(k, 'section', 'in no section' if i not in order else 'in more than one place of the sections', '')
            if sorted(order) == sorted(real):
                add(0, 'section', 'the sections list the slides in another order', '')
    before = set()
    for n, (_, slide) in enumerate(deck.slides, 1):
        root = deck.part(slide)
        if root is None:
            add(n, 'file', 'the slide cannot be read', slide)
            continue
        check_shapes(deck, n, slide, root, add)
        check_timing(n, root, add)
        check_transition(n, root, before, add)
        before = {c.get('name') for c in root.iter(P + 'cNvPr') if c.get('name', '').startswith('!!')}
        for el in root.iter():
            if local(el) == 'summaryZm':
                add(n, 'zoom', 'Summary Zoom: use one Section Zoom per chapter', '')
            if local(el) == 'sectionZmObj' and el.get('sectionId') not in [s for s, _ in sections]:
                add(n, 'section', 'a Section Zoom to a section that does not exist', el.get('sectionId') or '')
        notes = deck.part(deck.related(slide, 'notesSlide') or '')
        for sp in notes.iter(P + 'sp') if notes is not None else ():
            ph = sp.find(f'{P}nvSpPr/{P}nvPr/{P}ph')
            text = ''.join(t.text or '' for t in sp.iter(A + 't')).strip()
            if ph is not None and ph.get('type') == 'body' and text:
                add(n, 'notes', 'speaker notes', text[:40])
    for name, why in deck.bad:
        add(0, 'file', why, name)
    return len(deck.slides), sorted(found, key=lambda x: (x[0], x[1], x[2] if x[1] in WARNINGS else ''))


def next_steps(rows, warnings):
    """What to do now: fixing first, the checks by hand only once the file is clean."""
    if rows:
        out = ['next: fix these in the generator script, build again, then run this again']
        if {r[1] for r in rows} & {'trigger', 'time', 'path', 'target', 'morph', 'zoom', 'section'}:
            here = Path(__file__).resolve().parent.parent / 'references' / 'animation-xml.md'
            out.append(f'read {here if here.exists() else REFERENCES_URL + "animation-xml.md"}: how to build animations, Morph and zooms')
        return out
    out = ['next: look at each warning'] if warnings else []
    return out + [
        'by hand: play every slide forwards and back in PowerPoint: one idea per click, no repair prompt, zooms return to the agenda',
        'by hand: every slide at full size: frames, crops and badges on screenshots, text in pictures 10 pt or more',
        'by hand: every number has a source, every symbol is explained on its slide, check_zh.py on the text',
        'by hand: say in the hand-off what was not played in PowerPoint']


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('file', help='the .pptx file')
    ap.add_argument('--json', action='store_true', help='print the findings as JSON')
    a = ap.parse_args()
    try:
        slides, found = check(a.file)
    except (OSError, ValueError, zipfile.BadZipFile) as e:
        print(f'could not check the file: {e}', file=sys.stderr)
        sys.exit(2)
    if not slides:
        print('could not check the file: it has no slides', file=sys.stderr)
        sys.exit(2)
    rows = [f for f in found if f[1] not in WARNINGS]
    warns = []  # one line per slide and reason, with the number of texts
    for n, kind, detail, text in (f for f in found if f[1] in WARNINGS):
        if warns and warns[-1][:3] == [n, kind, detail]:
            warns[-1][4] += 1
        else:
            warns.append([n, kind, detail, text, 1])
    warns = [(n, kind, detail, text if c == 1 else f'{text} (and {c - 1} more)') for n, kind, detail, text, c in warns]
    if a.json:
        keys = ('slide', 'kind', 'detail', 'text')
        print(json.dumps([dict(zip(keys, r)) for r in rows] + [dict(zip(keys, r), warning=True) for r in warns], ensure_ascii=False, indent=1))
    else:
        for lead, part in (('', rows), ('warning: ', warns)):
            for n, kind, detail, text in part:
                print(f'{lead}slide {n or "-":>3}  {kind:<11} {detail}  {text}'.rstrip())
        for line in next_steps(rows, warns):
            print(line)
        print(f'{slides} slide(s), {len(rows)} problem(s), {len(warns)} warning(s)')
    sys.exit(1 if rows else 0)


if __name__ == '__main__':
    main()
