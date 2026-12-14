#!/usr/bin/env python3
"""Check a built Slidev deck against the slidev-decks skill rules.

Walks every slide and every click step with the arrow key and reports:
  outside      element runs past the slide edge
  clipped      content cut off inside a box with hidden overflow
  wrap         heading, quiz question, table header, row label (tables and rows layouts), focus item,
               tile label or short table cell (8 characters or fewer) on more than one line
  dim          visible text with opacity below 0.95
  small        visible text under 22 px (footer and chapter label excepted)
  table        table header smaller than its body, colored or thick-ruled table header
  size         title, code block or terminal text off the size spec (54, 31, 29 px)
  diagram      diagram or picture smaller than 70 % of the content width and height (in the definition layout,
               of the right-hand column)
  statement    statement sentence wrapped in a card, shadow, box or colored bar
  quiz-icon    icon or check mark on a quiz option
  symbol       special symbols: circled numbers, arrows, check marks outside code and terminal output; full-width brackets or slash
               inside diagrams (slide text follows zh-TW punctuation, which uses full-width brackets)
  event-word   wording tied to one class or event
  contrast     text below 4.5:1 against its background. Not checked: code and terminals (the highlight band
               costs some syntax colors contrast, which is accepted) and text inside an SVG
  contrast-bg  (warning) text over a background image or gradient: its contrast cannot be computed, look at it
  early-bg     inline code, mark or label whose background already shows while its text is still transparent.
               Not checked: blocks and table cells (their fill may come first), ::before, ::after, borders
  decor        blurred shadow, drop-shadow, text-shadow, gradient that fades, rounded corner on something
               painted. Allowed: hard-edged rings and bands, striped fills, round dots up to 24 px,
               corners up to 4 px on inline code.
               --variant ui allows shadows and corners. Not checked: ::before, ::after, inside an SVG
  emoji        emoji outside code and terminal output
  title        title with a question mark, or centered (cover, section and end slides excepted)
  wording      a cell or label that only says 同左 or 兩者相同: merge the two cells instead
  reference    (warning) 上例, 前面的表, 原本的狀態: the slide may lean on data shown on another slide
  formula      (warning) math written as plain text instead of KaTeX: an equation with
               + − × ÷, ∑ √ ∫, a Δ variable, a letter with ≤ ≥ ≠ ≈, or ^ / _{ } sub- and superscripts
  outline      the deck does not match its per-slide animation analysis (OUTLINE-<deck>.md, given with
               --outline): a different number of slides, a slide marked animated with no click step, a slide
               with click steps marked static, a static slide with no reason, a click count different from the
               OUTLINE's steps column (header containing 步數 or clicks), or no --outline at all
  theme        (with --theme) no accent picker in the nav bar, or a color that does not follow the viewer's
               accent: the deck is loaded with a test accent (紅 #c53228) and every element, SVG included,
               still drawn in the hue of the default accent (or of --old-accent) is reported

Usage:
  npx slidev build --base ./ && npx vite preview --outDir dist --port 4173 &
  python3 check_slides.py http://localhost:4173/ --outline OUTLINE-<deck>.md [--shots shots/] [--json] [--expect TEXT] [--theme [--old-accent HEX]] [--variant ui]

Warnings are printed but do not fail the deck. The last line is always the count, after the next steps.

--outline FILE: the deck's OUTLINE, one row per slide with a column whose header contains "animated", each cell
  `animated` or `static: reason`. Writing it is the step that decides, slide by slide, whether steps make the
  content easier to understand; without it the deck fails, so the analysis cannot be skipped. The share of
  animated slides is printed for information only; there is no minimum.

--expect TEXT: stop with exit code 2 unless TEXT appears on some slide (guards against checking a stale build).
--theme: a second pass for theme colors (see "theme" above); its screenshots, if any, show the test accent.
--old-accent HEX: also report this color's hue (for example a teal an older deck hard-coded); repeatable.

Needs Playwright for Python (uv tool install playwright, or uv pip install playwright)
and a Chromium (playwright install chromium, or --chrome /path/to/chrome).
Exit code 0: no problems. 1: problems found. 2: the deck could not be checked.
"""
import argparse
import asyncio
import json
import os
import re
import sys
from pathlib import Path

# Any CSS color as [r, g, b, alpha] (0-255, alpha 0-1), or null for none, url() and the like. Painted on a
# canvas, because Chromium also returns color(srgb ...) and oklch(...) from getComputedStyle, not only rgb().
COLOR_JS = r"""
  const rgba = (() => {
    const cv = document.createElement('canvas');
    cv.width = cv.height = 1;
    const x = cv.getContext('2d', { willReadFrequently: true });
    const seen = new Map();
    return (c) => {
      if (!seen.has(c)) {
        let v = null;
        if (CSS.supports('color', c)) {
          x.clearRect(0, 0, 1, 1);
          x.fillStyle = c;
          x.fillRect(0, 0, 1, 1);
          const d = x.getImageData(0, 0, 1, 1).data;
          v = [d[0], d[1], d[2], d[3] / 255];
        }
        seen.set(c, v);
      }
      return seen.get(c);
    };
  })();
  const alpha = (c) => (rgba(c) || [0, 0, 0, 0])[3];
"""

CHECK_JS = r"""
([n, variant]) => {
""" + COLOR_JS + r"""
  const page = document.querySelector('.slidev-page-' + n);
  if (!page) return null;
  const S = page.getBoundingClientRect();
  const sc = S.width / 1920;
  const out = [], decorSeen = new Set();
  const zw = (t) => String(t || '').replace(/[\u200B-\u200D\u2060\uFEFF]/g, '');
  const short = (el) => zw(el.textContent).trim().replace(/\s+/g, ' ').slice(0, 40);
  const cls = (el) => String(el.className && el.className.baseVal !== undefined ? el.className.baseVal : el.className || el.tagName);
  const ownTextOf = (el) => [...el.childNodes].some(c => c.nodeType === 3 && zw(c.textContent).trim());
  const visible = (el) => {
    for (let e = el; e && e !== page.parentElement; e = e.parentElement) {
      const c = getComputedStyle(e);
      if (c.display === 'none' || c.visibility === 'hidden') return false;
    }
    return true;
  };
  const codeLike = 'pre, .slidev-code, .shiki-magic-move-container, .term-body';
  const lum = (c) => c.slice(0, 3).map(v => { v /= 255; return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }).reduce((t, v, i) => t + v * [0.2126, 0.7152, 0.0722][i], 0);
  const over = (f, b) => [0, 1, 2].map(i => f[i] * f[3] + b[i] * (1 - f[3]));
  // the color behind an element's text, or null when an image or gradient is part of it
  const backOf = (el) => {
    const layers = [];
    const range = document.createRange();
    range.selectNodeContents(el);
    const t = range.getBoundingClientRect(), x = (t.left + t.right) / 2, y = (t.top + t.bottom) / 2;
    for (let e = el; e; e = e.parentElement) {
      // a label may be placed outside its parent (a tick below a bar): that parent is not behind it
      const q = e.getBoundingClientRect();
      if (page.contains(e) && (x < q.left || x > q.right || y < q.top || y > q.bottom)) continue;
      const c = getComputedStyle(e), b = rgba(c.backgroundColor);
      if (c.backgroundImage !== 'none') return null;
      if (b && b[3] > 0) layers.push(b);
      if (b && b[3] > 0.99) break;
    }
    return layers.reduceRight((under, l) => over(l, under), [255, 255, 255]);
  };
  // a gradient fades when two neighbouring stops differ in both color and position (stripes do not)
  const fades = (img) => (img.match(/gradient\((?:[^()]|\([^()]*\))*\)/g) || []).some(g => {
    const stops = [...g.matchAll(/((?:rgba?|hsla?|oklch|oklab|lab|lch|color)\([^()]*\))\s*([^,)]*)/g)].map(m => [m[1], m[2].trim()]);
    return stops.some((t, i) => i && t[0] !== stops[i - 1][0] && (t[1] !== stops[i - 1][1] || !t[1]));
  });
  const opacityOf = (el) => { let o = 1; for (let e = el; e && e !== page; e = e.parentElement) o *= +getComputedStyle(e).opacity; return o; };

  for (const el of page.querySelectorAll('*')) {
    if (el.closest('svg') && el.tagName.toLowerCase() !== 'svg') continue;
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height || !visible(el)) continue;
    const cs = getComputedStyle(el);
    const op = opacityOf(el);
    if (op < 0.05) continue;
    if (r.right > S.right + 2 || r.bottom > S.bottom + 2 || r.left < S.left - 2 || r.top < S.top - 2) out.push(['outside', cls(el), short(el)]);
    if (['hidden', 'clip'].includes(cs.overflowX) && el.scrollWidth > el.clientWidth + 2 && !el.closest('.slidev-code')) out.push(['clipped', cls(el), short(el)]);
    const decor = [];
    if (variant !== 'ui') {
      // the third length of each shadow is its blur; without blur it is a ring or a band
      const blurred = (v) => v.split(/,(?![^(]*\))/).some(p => parseFloat((p.replace(/[a-z]+\([^)]*\)/g, '').match(/-?[\d.]+px/g) || [])[2]) > 0);
      if (cs.boxShadow !== 'none' && blurred(cs.boxShadow)) decor.push('shadow');
      if (cs.textShadow !== 'none' && ownTextOf(el)) decor.push('text-shadow');
      if (/drop-shadow/.test(cs.filter)) decor.push('drop-shadow');
      const radius = Math.max(...['TopLeft', 'TopRight', 'BottomLeft', 'BottomRight'].map(k => parseFloat(cs['border' + k + 'Radius'])));
      const border = ['Top', 'Right', 'Bottom', 'Left'].some(k => parseFloat(cs['border' + k + 'Width']) > 0 && alpha(cs['border' + k + 'Color']) > 0);
      const painted = border || alpha(cs.backgroundColor) > 0 || cs.backgroundImage !== 'none' || ['IMG', 'VIDEO'].includes(el.tagName);
      const allowed = el.tagName === 'CODE' && !el.closest('pre') && radius / sc <= 4.5;
      if (radius > 0 && painted && !allowed && Math.max(r.width, r.height) / sc > 24.5) decor.push('corner radius ' + cs.borderTopLeftRadius);
    }
    if (fades(cs.backgroundImage)) decor.push('gradient');
    for (const d of decor) {
      // once per slide and class, not once per inline code
      const what = d + ' on ' + (el.tagName === 'CODE' ? 'inline code' : cls(el));
      if (!decorSeen.has(what)) out.push(['decor', what, short(el)]);
      decorSeen.add(what);
    }
    const ownText = ownTextOf(el);
    // inline only: a block or a cell may show its fill first (zebra rows, an empty box to be filled in)
    if (ownText && alpha(cs.color) < 0.05 && cs.display.startsWith('inline') && (alpha(cs.backgroundColor) > 0 || cs.backgroundImage !== 'none'))
      out.push(['early-bg', 'background shows before its text, hide both', short(el)]);
    if (ownText && op >= 0.95 && alpha(cs.color) > 0 && !el.closest(codeLike)) {
      const back = backOf(el);
      if (!back) out.push(['contrast-bg', 'text over an image or gradient', short(el)]);
      else {
        const a = lum(over(rgba(cs.color), back)), b = lum(back), ratio = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
        if (ratio < 4.5) out.push(['contrast', ratio.toFixed(2) + ':1, ' + cs.color + ' on rgb(' + back.map(Math.round).join(', ') + ')', short(el)]);
      }
    }
    if (ownText && alpha(cs.color) > 0) {
      // dimmed code lines are the line-highlight convention, not text dimming
      if (op < 0.95 && !el.closest('.slidev-code, .shiki-magic-move-container')) out.push(['dim', 'opacity ' + op.toFixed(2), short(el)]);
      const fs = parseFloat(cs.fontSize) / sc;
      if (fs < 21.5 && !el.closest('.tb-foot, .tb-chap, .slidev-page-footer')) out.push(['small', Math.round(fs) + ' px', short(el)]);
    }
  }

  const one = 'h1, .qz-q, th, .cmp-h, .cmp-k, .fc-index li, .tile-label, .tile-value, .def-word, .rows-title, .rows-mark, td';
  for (const el of page.querySelectorAll(one)) {
    if (!visible(el) || !zw(el.textContent).trim()) continue;
    // table cells: only short ones (a label or a one-word result) must stay on one line
    if (el.tagName === 'TD' && zw(el.textContent).trim().replace(/\s+/g, '').length > 8) continue;
    // count rendered text lines, not box height (grid rows stretch cells)
    const range = document.createRange();
    range.selectNodeContents(el);
    const fsPx = parseFloat(getComputedStyle(el).fontSize);
    const bottoms = [...range.getClientRects()].filter(r => r.width > 1).map(r => r.bottom).sort((a, b) => a - b);
    let lines = bottoms.length ? 1 : 0;
    for (let i = 1; i < bottoms.length; i++) if (bottoms[i] - bottoms[i - 1] > fsPx * 0.8) lines++;
    if (lines > 1) out.push(['wrap', cls(el), short(el)]);
  }

  for (const t of page.querySelectorAll('table, .cmp')) {
    const head = t.querySelector('th, .cmp-h');
    const body = t.querySelector('td, .cmp-v');
    if (!head || !body) continue;
    const hs = getComputedStyle(head), bs = getComputedStyle(body);
    if (parseFloat(hs.fontSize) < parseFloat(bs.fontSize) - 6) out.push(['table', 'header ' + Math.round(parseFloat(hs.fontSize) / sc) + ' px < body ' + Math.round(parseFloat(bs.fontSize) / sc) + ' px', short(head)]);
    for (const h of t.querySelectorAll('th, .cmp-h')) {
      const c = getComputedStyle(h);
      const m = rgba(c.backgroundColor);
      if (m) {
        const [r, g, b, a] = m;
        // a translucent color shows only its alpha's share of the tint
        if ((Math.max(r, g, b) - Math.min(r, g, b)) * a > 24) out.push(['table', 'colored header ' + c.backgroundColor, short(h)]);
      }
      for (const side of ['Top', 'Bottom']) if (parseFloat(c['border' + side + 'Width']) > 1.5 / sc + 0.5) out.push(['table', 'thick header rule ' + c['border' + side + 'Width'], short(h)]);
    }
  }

  if (page.querySelector('.slidev-layout.tb-statement, .slidev-layout.statement')) {
    const b = page.querySelector('.st-body') || page.querySelector('.slidev-layout');
    const c = getComputedStyle(b);
    if (c.boxShadow !== 'none' || parseFloat(c.borderLeftWidth) > 0 || (alpha(c.backgroundColor) > 0 && b.classList.contains('st-body')))
      out.push(['statement', 'card, shadow or bar around the sentence', short(b)]);
  }
  // sizes from the spec (px on the 1920 canvas): title 54, code 31, terminal 29
  const lay = page.querySelector('.slidev-layout');
  const content = lay && !/tb-(cover|section|statement|end|bento|obj)\b/.test(lay.className);
  const spec = [[content ? '.slidev-layout > h1, .tb-head > h1, .tb-title > h1' : null, 54, 'title'], ['.slidev-code', 31, 'code'], ['.term-body', 29, 'terminal']];
  for (const [sel, want, name] of spec) {
    if (!sel) continue;
    const el = [...page.querySelectorAll(sel)].find(e => e.getBoundingClientRect().width && visible(e));
    if (!el) continue;
    const got = parseFloat(getComputedStyle(el).fontSize) / sc;
    if (Math.abs(got - want) > 2.5 && !(name !== 'title' && got < want && el.dataset.fit)) out.push(['size', name + ' ' + Math.round(got) + ' px, spec ' + want + ' px', short(el)]);
  }
  // diagrams fill the content area: at least 70 % of its width (1760 px) or of its height (720 px)
  for (const d of page.querySelectorAll('svg, img')) {
    if (d.closest('.acp-wrap, .slidev-nav, button') || (d.parentElement && d.parentElement.closest('svg'))) continue;
    const r = d.getBoundingClientRect();
    const w = r.width / sc, h = r.height / sc;
    if (w < 300 || !visible(d)) continue;
    // the content area is the whole 1760 px, except in the definition layout, whose body is the right-hand column
    const col = d.closest('.def-body');
    const areaW = col ? col.getBoundingClientRect().width / sc : 1760;
    if (w < areaW * 0.7 && h < 720 * 0.7) out.push(['diagram', Math.round(w) + ' x ' + Math.round(h) + ' px, under 70 % of the content area', d.getAttribute('src') || 'svg']);
  }
  if (page.querySelector('.qz-opt svg, .qz-check')) out.push(['quiz-icon', '', '']);
  const txt = page.innerText || '';
  const svgTxt = [...page.querySelectorAll('svg text')].map(t => t.textContent).join(' ');
  // code and terminal output are shown as they are: docker compose really prints a check mark
  let prose = '';
  const walk = document.createTreeWalker(page, NodeFilter.SHOW_TEXT);
  while (walk.nextNode()) {
    const el = walk.currentNode.parentElement;
    if (!el.closest('svg, style, script, ' + codeLike) && visible(el)) prose += walk.currentNode.textContent + ' ';
  }
  const sym = (prose + svgTxt).match(/[①-⑳❶-❿→←✓✔✅]/g) || [];
  const fw = svgTxt.match(/[（）／]/g) || [];
  if (sym.length || fw.length) out.push(['symbol', [...new Set([...sym, ...fw])].join(' '), fw.length ? 'in a diagram' : '']);
  // emoji by default (not © ™ ▶) or a symbol forced into emoji style; ✅ is already a symbol
  const emo = (prose + svgTxt).replace(/✅/g, '').match(/\p{Emoji_Presentation}|\p{Extended_Pictographic}\uFE0F/gu) || [];
  if (emo.length) out.push(['emoji', [...new Set(emo)].join(' '), '']);
  for (const h of page.querySelectorAll('h1')) {
    const t = zw(h.textContent).trim();
    if (!t || !visible(h)) continue;
    if (/[?？]/.test(t)) out.push(['title', 'a question', short(h)]);
    if (lay && /(^|\s)(tb-)?(cover|section|end)(\s|$)/.test(lay.className)) continue;
    const range = document.createRange();
    range.selectNodeContents(h);
    const b = range.getBoundingClientRect();
    if (Math.abs((b.left + b.right) - (S.left + S.right)) / 2 < 30 * sc && b.left - S.left > 200 * sc) out.push(['title', 'centered', short(h)]);
  }
  for (const el of page.querySelectorAll('*')) {
    if (ownTextOf(el) && /^(同左|兩者相同)[。.]?$/.test(zw(el.textContent).trim()) && visible(el)) out.push(['wording', 'merge the cells instead', short(el)]);
  }
  const ref = prose.match(/(?<!以)上例|前面的表|原本的狀態/g);
  if (ref) out.push(['reference', [...new Set(ref)].join(' '), 'is the data on this slide?']);
  // formula written as plain text instead of KaTeX (warning only, not counted as a problem)
  const fx = /(=[^=]*[+−×÷]|[+−×÷][^=]*=|[∑√∫]|Δ[A-Za-z]|\b[A-Za-z]\w?\s*[≤≥≠≈]\s*[\w(−-]|\w\^\{?\w|\w_\{\w)/;
  const plain = [...page.querySelectorAll('svg text, p, li, td, th, span, div')].filter(e =>
    !e.closest('.katex, .slidev-code, .term-body, pre, code, .slidev-nav') && visible(e) &&
    [...e.childNodes].some(c => c.nodeType === 3 && fx.test(c.textContent)));
  for (const e of plain.slice(0, 6)) out.push(['formula', 'plain-text math, consider KaTeX', short(e)]);
  const ev = txt.match(/本課程|學員|講師|助教|休息 ?\d+ ?分鐘|今天 ?\d+ ?小時/);
  if (ev) out.push(['event-word', ev[0], '']);
  return out;
}
"""


THEME_JS = r"""
([n, hues, th]) => {
""" + COLOR_JS + r"""
  const page = document.querySelector('.slidev-page-' + n);
  if (!page) return null;
  const out = [];
  const rgb = (c) => { const v = rgba(c); return v && v[3] >= 0.2 ? v.slice(0, 3) : null; };
  const hsl = ([r, g, b]) => {
    r /= 255; g /= 255; b /= 255;
    const mx = Math.max(r, g, b), mn = Math.min(r, g, b), l = (mx + mn) / 2, d = mx - mn;
    if (!d) return [0, 0, l];
    const s = d / (1 - Math.abs(2 * l - 1));
    let h = mx === r ? ((g - b) / d) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4;
    return [(h * 60 + 360) % 360, s, l];
  };
  const near = (c) => {
    const v = rgb(c); if (!v) return false;
    const [h, s, l] = hsl(v);
    if (s < 0.3 || l < 0.12 || l > 0.9) return false;
    if (Math.min(Math.abs(h - th), 360 - Math.abs(h - th)) < 12) return false;
    return hues.some(x => Math.min(Math.abs(h - x), 360 - Math.abs(h - x)) < 12);
  };
  const short = (el) => (el.textContent || el.getAttribute('class') || el.tagName).trim().replace(/\s+/g, ' ').slice(0, 40);
  for (const el of page.querySelectorAll('*')) {
    const r = el.getBoundingClientRect();
    if (!r.width && !r.height) continue;
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden' || +cs.opacity < 0.05) continue;
    const props = ['color', 'backgroundColor', 'borderTopColor', 'borderLeftColor', 'outlineColor', 'fill', 'stroke'];
    for (const pr of props) {
      if (pr === 'color' && ![...el.childNodes].some(c => c.nodeType === 3 && c.textContent.trim())) continue;
      if (pr.startsWith('border') && !parseFloat(cs[pr.replace('Color', 'Width')])) continue;
      if (pr === 'outlineColor' && cs.outlineStyle === 'none') continue;
      if ((pr === 'fill' || pr === 'stroke') && !el.closest('svg')) continue;
      if (pr === 'stroke' && (cs.stroke === 'none' || !parseFloat(cs.strokeWidth))) continue;
      if (near(cs[pr])) { out.push(['theme', pr + ' ' + cs[pr] + ' does not follow the accent', short(el)]); break; }
    }
  }
  return out;
}
"""


async def theme_pass(base, chrome, settle, old):
    """Load the deck with a test accent and list every element still drawn in an old accent's hue."""
    from playwright.async_api import async_playwright
    problems = {}
    test = '#c53228'

    def hue(x):
        r, g, b = (int(x.lstrip('#')[i:i + 2], 16) / 255 for i in (0, 2, 4))
        mx, mn = max(r, g, b), min(r, g, b)
        d = mx - mn
        if not d:
            return 0
        h = ((g - b) / d) % 6 if mx == r else (b - r) / d + 2 if mx == g else (r - g) / d + 4
        return (h * 60 + 360) % 360

    async with async_playwright() as p:
        kw = {'executable_path': chrome} if chrome else {}
        browser = await p.chromium.launch(**kw)
        pg = await browser.new_page(viewport={'width': 1920, 'height': 1080})
        await pg.goto(base.rstrip('/') + '/#/1', wait_until='networkidle')
        default = await pg.evaluate("getComputedStyle(document.body).getPropertyValue('--accent').trim()")
        hues = [hue(x) for x in old]
        if default.startswith('#') and len(default) == 7:
            hues.append(hue(default))
        if not await pg.query_selector('.acp-wrap'):
            problems[(0, 'theme', 'no accent picker in the nav bar', 'custom-nav-controls.vue')] = '0'
        await pg.evaluate(f"try {{ localStorage.setItem('ui-accent', '{test}'); localStorage.setItem('deck-transition', 'none') }} catch (e) {{}}")
        await pg.reload(wait_until='networkidle')
        await pg.wait_for_timeout(settle)
        n, guard = 1, 0
        while guard < 3000 and hues:
            guard += 1
            res = await pg.evaluate(THEME_JS, [n, hues, hue(test)])
            if res is None:
                break
            url = pg.url
            click = url.split('clicks=')[1] if 'clicks=' in url else '0'
            for item in res:
                problems.setdefault((n, item[0], item[1], item[2]), click)
            await pg.keyboard.press('ArrowRight')
            await pg.wait_for_timeout(settle)
            if pg.url == url:
                break
            m = pg.url.split('#/')[1].split('?')[0]
            n = int(m) if m.isdigit() else n
        await browser.close()
    return problems


async def run(base, shots, chrome, settle, expect=None, variant='teaching'):
    from playwright.async_api import async_playwright
    problems = {}
    found = expect is None
    async with async_playwright() as p:
        kw = {'executable_path': chrome} if chrome else {}
        browser = await p.chromium.launch(**kw)
        pg = await browser.new_page(viewport={'width': 1920, 'height': 1080})
        await pg.goto(base.rstrip('/') + '/#/1', wait_until='networkidle')
        await pg.evaluate("try { localStorage.setItem('deck-transition', 'none') } catch (e) {}")
        await pg.reload(wait_until='networkidle')
        await pg.wait_for_timeout(settle)
        n, guard = 1, 0
        maxclick = {}
        while guard < 3000:
            guard += 1
            res = await pg.evaluate(CHECK_JS, [n, variant])
            if not found:
                text = await pg.evaluate("(n) => { const p = document.querySelector('.slidev-page-' + n); return p ? p.innerText : '' }", n)
                found = expect in text
            if res is None:
                print(f'slide {n}: not found', file=sys.stderr)
                return None
            url = pg.url
            click = url.split('clicks=')[1] if 'clicks=' in url else '0'
            maxclick[n] = max(maxclick.get(n, 0), int(click) if click.isdigit() else 0)
            for item in res:
                key = (n, item[0], item[1], item[2])
                problems.setdefault(key, click)
            if shots:
                await pg.screenshot(path=os.path.join(shots, f's{n:03d}_{click}.png'))
            await pg.keyboard.press('ArrowRight')
            await pg.wait_for_timeout(settle)
            new = pg.url
            if new == url:
                break
            m = new.split('#/')[1].split('?')[0]
            n = int(m) if m.isdigit() else n
        await browser.close()
    if not found:
        print(f'--expect: {expect!r} is on no slide: the server may be serving a stale build', file=sys.stderr)
        return None
    problems[('clicks',)] = maxclick
    return problems


def outline_rows(path):
    """Rows of the OUTLINE table: {slide number: (animation cell, steps cell or None)}."""
    rows, col, scol, num = {}, None, None, 0
    for line in open(path, encoding='utf-8'):
        if not line.lstrip().startswith('|'):
            if rows:
                break  # end of the table: a later one (a glossary, say) holds no slides
            continue
        cells = [c.strip() for c in line.strip().strip('|').split('|')]
        if col is None:
            hits = [i for i, c in enumerate(cells) if 'animated' in c.lower()]
            if hits:
                col = hits[0]
                st = [i for i, c in enumerate(cells) if '步數' in c or 'clicks' in c.lower()]
                scol = st[0] if st else None
            continue
        if set(''.join(cells)) <= set('-: '):
            continue
        num += 1
        n = int(cells[0]) if cells[0].isdigit() else num
        steps = cells[scol] if scol is not None and scol < len(cells) else None
        rows[n] = (cells[col] if col < len(cells) else '', steps)
    return rows


def outline_problems(path, maxclick):
    """Compare the per-slide animation analysis with the click steps the built deck really has."""
    out = {}
    def add(n, detail, text=''):
        out[(n, 'outline', detail, text)] = '0'
    if not path:
        add(0, 'no --outline', 'write OUTLINE-<deck>.md (animated or static: reason for every slide) and pass it')
        return out
    try:
        rows = outline_rows(path)
    except OSError as e:
        add(0, 'outline unreadable', str(e))
        return out
    if len(rows) != len(maxclick):
        add(0, 'slide count', f'OUTLINE has {len(rows)} rows, the deck has {len(maxclick)} slides')
    for n in sorted(maxclick):
        cell, steps = rows.get(n, (None, None))
        has = maxclick[n] > 0
        if steps not in (None, '') and steps.isdigit() and int(steps) != maxclick[n]:
            add(n, 'steps', f'OUTLINE says {steps} click(s), the slide has {maxclick[n]}')
        low = (cell or '').lower()
        if cell is None:
            add(n, 'missing row', 'no OUTLINE row for this slide')
        elif low == 'animated':
            if not has:
                add(n, 'no click step', 'marked animated, but the slide has no click step')
        elif low.startswith('static'):
            reason = re.sub(r'^static\s*[:：]?\s*', '', cell, flags=re.I).strip()
            if not reason or reason in ('理由', '<理由>', '<reason>'):  # same test as new_deck.py --check
                add(n, 'static without reason', cell)
            if has:
                add(n, 'static with clicks', 'marked static, but the slide has click steps: update the OUTLINE')
        else:
            add(n, 'not analysed', cell or '(empty)')
    animated = sum(1 for c, _ in rows.values() if c.lower() == 'animated')
    print(f'OUTLINE: {animated} of {len(rows)} slides animated (for information)', file=sys.stderr)
    return out


REFERENCES_URL = 'https://github.com/seanyeh77/agent-skills/blob/main/plugins/teaching-materials-style/skills/slidev-decks/references/'
WARNINGS = {'formula', 'contrast-bg', 'reference'}


def next_steps(problems, warnings, theme, shots):
    """What to do now, at most 5 lines: fixing first, the manual checks only once the checker is satisfied."""
    if problems:
        return ["next: fix these, rebuild, restart the preview, then run again with --expect '<text you changed>'"]
    out = []
    if warnings:
        out.append('next: decide on each warning: fix it, or leave it when it is right as it is')
    if not theme:
        out.append('next: run again with --theme (accent picker and colors)')
    out.append('by hand: ' + (f'look at the screenshots in {shots}' if shots else 'run with --shots DIR and look at the screenshots')
               + ': each slide alone must show the data, symbols and terms it needs')
    out.append('by hand: every SVG diagram at every click: lines through boxes, overlapping labels, text size and contrast')
    out.append('by hand: conclusions follow from what the slide shows, every number has a source, check_zh.py on the text')
    return out


def reference_line(variant):
    """What to read before the next step. The checker is also downloaded as a single file: then the address."""
    name = 'ui-variant.md' if variant == 'ui' else 'publish.md'
    local = Path(__file__).resolve().parent.parent / 'references' / name
    where = local if local.exists() else REFERENCES_URL + name
    return f'read {where}: ' + ('the UI look' if variant == 'ui' else 'before deploying, or with several decks in one repo')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('url', help='address of the built deck, for example http://localhost:4173/')
    ap.add_argument('--shots', help='folder for a screenshot of every slide and click')
    ap.add_argument('--chrome', help='path to a Chrome or Chromium binary')
    ap.add_argument('--settle', type=int, default=900, help='wait after each step in ms (default 900)')
    ap.add_argument('--json', action='store_true', help='print the problems as JSON')
    ap.add_argument('--expect', help='text that must appear on some slide (exit 2 if not: stale build)')
    ap.add_argument('--theme', action='store_true', help='also check that every accent color follows the viewer\'s choice')
    ap.add_argument('--outline', help='OUTLINE-<deck>.md with the per-slide animation analysis (required)')
    ap.add_argument('--variant', choices=['teaching', 'ui'], default='teaching', help='ui: the ui-design-system look, which allows shadows and rounded corners')
    ap.add_argument('--old-accent', action='append', default=[], help='an older accent the deck may still hard-code (hex), repeatable')
    a = ap.parse_args()
    if a.shots:
        os.makedirs(a.shots, exist_ok=True)
    try:
        problems = asyncio.run(run(a.url, a.shots, a.chrome, a.settle, a.expect, a.variant))
    except Exception as e:  # noqa: BLE001
        print(f'could not check the deck: {e}', file=sys.stderr)
        sys.exit(2)
    if problems is None:
        sys.exit(2)
    problems.update(outline_problems(a.outline, problems.pop(('clicks',))))
    if a.theme:
        try:
            problems.update(asyncio.run(theme_pass(a.url, a.chrome, a.settle, a.old_accent)))
        except Exception as e:  # noqa: BLE001
            print(f'could not run the theme pass: {e}', file=sys.stderr)
            sys.exit(2)
    allrows = [{'slide': k[0], 'click': v, 'kind': k[1], 'detail': k[2], 'text': k[3]} for k, v in sorted(problems.items())]
    rows = [r for r in allrows if r['kind'] not in WARNINGS]
    warns = [r for r in allrows if r['kind'] in WARNINGS]
    if a.json:
        print(json.dumps(rows + [dict(r, warning=True) for r in warns], ensure_ascii=False, indent=1))
    else:
        for r in rows:
            print(f"slide {r['slide']:>3} click {r['click']:>2}  {r['kind']:<10} {r['detail']}  {r['text']}")
        for r in warns:
            print(f"warning: slide {r['slide']:>3} click {r['click']:>2}  {r['kind']:<10} {r['detail']}  {r['text']}")
        for line in next_steps(len(rows), len(warns), a.theme, a.shots):
            print(line)
        if not rows or a.variant == 'ui':
            print(reference_line(a.variant))
        # last line: the CI of existing decks reads it with tail -1
        print(f'{len(rows)} problem(s), {len(warns)} warning(s)')
    sys.exit(1 if rows else 0)


if __name__ == '__main__':
    main()
