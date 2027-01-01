#!/usr/bin/env python3
"""Check a built Slidev deck against the slidev-decks skill rules.

Walks every slide and every click step with the arrow key, waits until each step has played to its end (no running
animation, no [data-busy], no change for 250 ms; at least --settle, at most 6 s longer) and reports:
  outside      element runs past the slide edge
  clipped      content cut off inside a box with hidden overflow, or a code line past the edge of its box
               (outside, clipped, covers: the screenshot of a Camera counts as large as its window)
  covers       text, table, code or picture over the words of the title, the chapter label or the note, or past the rule of
               the footer. Not checked: inside an iframe, shapes inside an SVG (its text is)
  wrap         heading, quiz question, table header, row label (tables and rows layouts), focus item,
               tile label or short table cell (8 characters or fewer) on more than one line
  amount       (warning) a number and its unit (27 / %) or the ends of a range (9– / 42) on two lines. Not checked:
               parts in elements of their own, inside an SVG
  dim          visible text with opacity below 0.95
  small        visible text under 22 px (footer and chapter label excepted)
  table        table header smaller than its body, colored or thick-ruled table header
  size         title, code block or terminal text off the size spec (54, 31, 29 px; 40 px in .term.big)
  diagram      diagram or picture smaller than 70 % of the content width and height (in the definition layout,
               of the right-hand column)
  snap         a click changes the opacity, color, background, fill, stroke or stroke width of something visible
               in less than 150 ms (120 ms for something that leaves). Not reported: words replaced by other
               words, terminal output, canvas, iframe, ::before, ::after
  shift        something that stays on screen with the same text moves by more than 1 px, or the frame around
               changed words does. Not reported: an element that animates its own position, and [data-busy]
  overlap      two filled boxes over each other by more than 2 px, neither inside the other in the page.
               Not checked: frames without a fill, inline labels, inside an SVG
  busy         [data-busy] is still set 6 s after the step began: a playback that never ends
  ghost        while a click plays, something shows for a moment and goes again without ever being fully there
               (opacity up by more than 0.1 to a peak below 0.9, then down): usually a part of another step that
               is on while an ancestor hides it, and the two opacities cross
  blink        something on screen before and after a click, same words and place, drops below half opacity
  drift        something moves more than 40 px while it fades in or out: it flies to or from a wrong place
  jump         something visible moves more than 40 px in one frame, or leaves its place by more than 8 px and is back
               within 100 ms (the layout around it changed height for a moment, such as a caption that types onto
               an extra line). Not checked for drift and jump: text whose words change (typing moves its edge),
               endless animations
  frame        (warning) a side of the accent frame on a screenshot (Camera.vue) runs through text or a control. A frame
               around something that floats over other content is reported too: leave it when it looks right
  dense        (warning) more than 450 characters visible at once in a step-by-step figure (.sd)
  note         (warning) a note of more than 36 characters (a Latin letter counts half): it no longer reads at a glance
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
  wording      a cell or label that says 同上, 同左 or 兩者相同: write it out, or merge the cells
  reference    (warning) 上例, 前面的表, 原本的狀態: the slide may lean on data shown on another slide
  formula      (warning) math written as plain text instead of KaTeX: an equation with
               + − × ÷, ∑ √ ∫, a Δ variable, a letter with ≤ ≥ ≠ ≈, or ^ / _{ } sub- and superscripts
  outline      the deck does not match its per-slide animation analysis (OUTLINE-<deck>.md, given with
               --outline): a different number of slides, a slide marked animated with no click step, a slide
               with click steps marked static, a static slide with no reason, a click count different from the
               OUTLINE's steps column (header containing 步數 or clicks), an animated slide whose 變化
               column is empty or holds a word outside the six (tables without that column are not
               checked for it), or no --outline at all
  reduced      (with --reduced-motion) a step ends in another picture for a viewer with reduced motion
  theme        (with --theme) no accent picker in the nav bar, or a color that does not follow the viewer's
               accent: the deck is loaded with a test accent (紅 #c53228) and every element, SVG included,
               still drawn in the hue of the default accent (or of --old-accent) is reported

Usage:
  npx slidev build --base ./ && npx vite preview --outDir dist --port 4173 &
  python3 check_slides.py http://localhost:4173/ --outline OUTLINE-<deck>.md [--shots shots/] [--json] [--expect TEXT] [--theme [--old-accent HEX]] [--variant ui] [--reduced-motion]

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
    const inCam = el.closest('.cam-page');  // Camera.vue: a picture larger than its window, cut on purpose
    if (!inCam && (r.right > S.right + 2 || r.bottom > S.bottom + 2 || r.left < S.left - 2 || r.top < S.top - 2)) out.push(['outside', cls(el), short(el)]);
    if (['hidden', 'clip'].includes(cs.overflowX) && el.scrollWidth > el.clientWidth + 2 && !el.closest('.slidev-code') && !el.matches('.cam')) out.push(['clipped', cls(el), short(el)]);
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
  // a number and its unit, or the two ends of a range, on two lines
  const amount = /\d[\d.,]*\s?[\u2013~\uFF5E]\s?\d[\d.,]*(?:\s?(?:%|[a-zA-Z\u00B5\u03BC]{1,3}(?![a-zA-Z])))?|\d[\d.,]*\s?(?:%|(?:[num\u00B5\u03BC]?s|min|[kKMGT]i?B|[kMG]?Hz|px)(?![a-zA-Z]))/g;
  for (const texts = document.createTreeWalker(page, NodeFilter.SHOW_TEXT); texts.nextNode();) {
    const t = texts.currentNode, el = t.parentElement;
    if (!/\d/.test(t.data) || el.closest('svg, style, script, ' + codeLike) || !visible(el)) continue;
    for (const m of t.data.matchAll(amount)) {
      const range = document.createRange();
      range.setStart(t, m.index);
      range.setEnd(t, m.index + m[0].length);
      const tops = [...range.getClientRects()].filter(r => r.width > 1).map(r => r.top);
      if (Math.max(...tops) - Math.min(...tops) > parseFloat(getComputedStyle(el).fontSize) * sc * 0.8) out.push(['amount', 'broken over two lines: &nbsp; before the unit, or white-space: nowrap', m[0].replace(/\s+/g, ' ')]);
    }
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
  const spec = [[content ? '.slidev-layout > h1, .tb-head > h1, .tb-title > h1' : null, 54, 'title'], ['.slidev-code', 31, 'code'],
    ['.term-body:not(.term.big .term-body)', 29, 'terminal'], ['.term.big .term-body', 40, 'big terminal']];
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
  for (const p of page.querySelectorAll('.tb-note-text')) {
    const n = [...p.textContent.trim()].reduce((s, c) => s + (c.charCodeAt(0) > 255 ? 1 : 0.5), 0);
    if (visible(p) && n > 36) out.push(['note', Math.ceil(n) + ' characters, 36 at most: leave the rest out', p.textContent.trim().slice(0, 24)]);
  }
  // Two filled boxes over each other. A frame without a fill may mark what is under it; inline labels are text.
  const boxes = [];
  for (const el of page.querySelectorAll('*')) {
    if (el.closest('svg') && el.tagName !== 'svg') continue;
    const c = getComputedStyle(el);
    if (c.display.startsWith('inline') || alpha(c.backgroundColor) < 0.5 || !visible(el) || opacityOf(el) < 0.05) continue;
    const r = el.getBoundingClientRect();
    const b = { el, l: r.left, t: r.top, r: r.right, b: r.bottom };
    for (let e = el.parentElement; e && page.contains(e); e = e.parentElement) {
      if (getComputedStyle(e).overflow === 'visible') continue;
      const q = e.getBoundingClientRect();
      b.l = Math.max(b.l, q.left); b.t = Math.max(b.t, q.top); b.r = Math.min(b.r, q.right); b.b = Math.min(b.b, q.bottom);
    }
    // the background of the whole slide is no box
    if (b.r - b.l > 2 && b.b - b.t > 2 && (b.r - b.l) * (b.b - b.t) < S.width * S.height * 0.95) boxes.push(b);
  }
  for (const [i, a] of boxes.entries()) for (const b of boxes.slice(i + 1)) {
    if (a.el.contains(b.el) || b.el.contains(a.el)) continue;
    const w = (Math.min(a.r, b.r) - Math.max(a.l, b.l)) / sc, h = (Math.min(a.b, b.b) - Math.max(a.t, b.t)) / sc;
    if (w > 2 && h > 2) out.push(['overlap', cls(b.el) + ' over ' + cls(a.el) + ', ' + Math.round(w) + ' x ' + Math.round(h) + ' px', short(b.el)]);
  }
  // a code block scrolls instead of growing, and nobody scrolls a slide: the end of a long line is simply missing
  const glyphs = (el) => {
    const rects = [], w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT), g = document.createRange();
    while (w.nextNode()) {
      const n = w.currentNode, end = n.data.trimEnd().length;
      if (!end) continue;
      g.setStart(n, n.data.length - n.data.trimStart().length); g.setEnd(n, end);
      rects.push(...g.getClientRects());
    }
    return rects.filter(q => q.width > 1);
  };
  for (const line of page.querySelectorAll('.slidev-code .line')) {
    if (!visible(line) || !line.textContent.trim()) continue;
    const past = (Math.max(...glyphs(line).map(q => q.right)) - line.closest('.slidev-code').getBoundingClientRect().right) / sc;
    if (past > 0) out.push(['clipped', 'code line ' + Math.ceil(past) + ' px past its box', short(line)]);
  }
  // the words of the title, not its block: a small label may stand on the right of a short title
  const heads = [...page.querySelectorAll('.tb-chap, .tb-head > h1, .tb-title > h1, .slidev-layout > h1, .tb-note-label, .tb-note-text')].filter(visible);
  const foot = [...document.querySelectorAll('.tb-foot')].find(visible);
  const footTop = foot ? foot.getBoundingClientRect().top : Infinity;
  for (const el of page.querySelectorAll('*')) {
    const solid = el.matches('.slidev-code, .term, table, img, video');
    if (!solid && (!ownTextOf(el) || el.closest('.slidev-code, .term, table'))) continue;
    if (el.closest('.tb-foot, style, script') || heads.some(h => h.contains(el)) || !visible(el) || opacityOf(el) < 0.05) continue;
    for (const q of solid ? [(el.closest('.cam') || el).getBoundingClientRect()] : glyphs(el)) {
      const h = heads.find(h => glyphs(h).some(t => Math.min(t.right, q.right) - Math.max(t.left, q.left) > 2 * sc && Math.min(t.bottom, q.bottom) - Math.max(t.top, q.top) > 2 * sc));
      const low = (q.bottom - footTop) / sc;
      if (!h && low <= 2) continue;
      out.push(['covers', cls(el) + (h ? ' over ' + short(h) : ' ' + Math.round(low) + ' px past the footer rule'), short(el)]);
      break;
    }
  }
  // Camera.vue: the frame on a screenshot. Along each side, count the places where the picture changes from one pixel
  // to the next: a line on empty ground has at most the borders it crosses (4 seen), one through text or buttons 12 to 26.
  for (const hl of page.querySelectorAll('.cam-hl.on')) {
    const img = hl.parentElement.querySelector('img.on');
    if (!img || !img.naturalWidth || !visible(hl)) continue;
    const a = img.getBoundingClientRect(), b = hl.getBoundingClientRect(), k = img.naturalWidth / a.width;
    const cv = Object.assign(document.createElement('canvas'), { width: img.naturalWidth, height: img.naturalHeight });
    const g = cv.getContext('2d', { willReadFrequently: true });
    let px;
    try { g.drawImage(img, 0, 0); px = g.getImageData(0, 0, cv.width, cv.height).data; } catch { continue; }
    const x = (b.left - a.left) * k, y = (b.top - a.top) * k, w = b.width * k, h = b.height * k;
    const thick = Math.max(1, 5 * sc * k), skip = Math.round(14 * w / hl.offsetWidth);
    const at = (u, v) => {
      const i = 4 * (Math.min(Math.max(Math.trunc(v), 0), cv.height - 1) * cv.width + Math.min(Math.max(Math.trunc(u), 0), cv.width - 1));
      return 0.2126 * px[i] + 0.7152 * px[i + 1] + 0.0722 * px[i + 2];
    };
    for (const [side, len, point] of [['top', w, (i, d) => at(x + i, y + d)], ['bottom', w, (i, d) => at(x + i, y + h - d)],
      ['left', h, (i, d) => at(x + d, y + i)], ['right', h, (i, d) => at(x + w - d, y + i)]]) {
      let most = 0;
      for (let s = 0; s <= 4; s++) {
        let n = 0;
        for (let i = skip; i + 3 < len - skip; i++) if (Math.abs(point(i + 3, s * thick / 4) - point(i, s * thick / 4)) > 30) { n++; i += 4; }
        most = Math.max(most, n);
      }
      if (most > 5) out.push(['frame', side + ' side runs through text or controls', img.getAttribute('alt') || '']);
    }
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
    if (ownTextOf(el) && /^[（(]?(同(上|下|左|右|前)(一?[列行格欄])?|兩者相同|〃|ditto|same as (above|left|before))([\s，,。.、；;：:（()）]|$)/i.test(zw(el.textContent).trim()) && visible(el)) out.push(['wording', 'write it out, or merge the cells', short(el)]);
  }
  const ref = prose.match(/(?<!以)上例|前面的表|原本的狀態/g);
  if (ref) out.push(['reference', [...new Set(ref)].join(' '), 'is the data on this slide?']);
  // formula written as plain text instead of KaTeX (warning only, not counted as a problem)
  const fx = /(=[^=]*[+−×÷]|[+−×÷][^=]*=|[∑√∫]|Δ[A-Za-z]|\b[A-Za-z]\w?\s*[≤≥≠≈]\s*[\w(−-]|\w\^\{?\w|\w_\{\w)/;
  const plain = [...page.querySelectorAll('svg text, p, li, td, th, span, div')].filter(e =>
    !e.closest('.katex, .slidev-code, .term-body, pre, code, .slidev-nav') && visible(e) &&
    [...e.childNodes].some(c => c.nodeType === 3 && fx.test(c.textContent)));
  for (const e of plain.slice(0, 6)) out.push(['formula', 'plain-text math, consider KaTeX', short(e)]);
  // Characters in a step-by-step figure at this step. The user rejected a figure with up to 662 and picked one with
  // at most 253 for the same content: 450 lies between them.
  const fig = page.querySelector('.sd');
  if (fig) {
    let chars = 0;
    for (const el of [fig, ...fig.querySelectorAll('*')]) {
      if (!ownTextOf(el) || el.closest('style, script') || !visible(el) || opacityOf(el) < 0.05) continue;
      for (const c of el.childNodes) if (c.nodeType === 3) chars += zw(c.textContent).replace(/\s+/g, '').length;
    }
    if (chars > 450) out.push(['dense', chars + ' characters in the figure, the limit is 450', '']);
  }
  const ev = txt.match(/本課程|學員|講師|助教|休息 ?\d+ ?分鐘|今天 ?\d+ ?小時/);
  if (ev) out.push(['event-word', ev[0], '']);
  return out;
}
"""


# How the picture changes on a click. Installed once per page load: start() before the key press, finish() after it.
# finish() returns when the step has played to its end, with [kind, detail, text, detail without size, size].
MOTION_JS = r"""
() => {
""" + COLOR_JS + r"""
  const MIN = 145;      // ms: a change of 150 ms is seen as a change, one of 100 ms as a switch
  const MIN_OUT = 115;  // ms, for something that leaves: it may make room a little faster (120 ms) than it came
  const MIN_SEEN = 100; // ms between the first and last intermediate value, for changes a script drives
  const EVERY = 50;     // ms between samples while a script changes the page
  const QUIET = 250;    // ms without a change before a step counts as finished
  const MAX = 6000;     // ms
  const zw = (t) => String(t || '').replace(/[​-‍⁠﻿]/g, '');
  const short = (el) => zw(el.textContent).trim().replace(/\s+/g, ' ').slice(0, 40);
  const ownText = (el) => [...el.childNodes].filter(c => c.nodeType === 3).map(c => zw(c.textContent)).filter(t => t.trim()).join('|');
  const name = (el) => {
    const c = String(el.className && el.className.baseVal !== undefined ? el.className.baseVal : el.className || '').trim().split(/\s+/)[0];
    return el.tagName.toLowerCase() + (c ? '.' + c : '');
  };
  const SKIP = /^(canvas|iframe|video|style|script|defs|marker|clippath|mask|title|desc)$/i;
  const SHAPE = /^(rect|circle|ellipse|path|line|polyline|polygon|text|tspan|image|use)$/i;
  const current = () => {
    const m = location.hash.match(/^#\/(\d+)/);
    if (m && document.querySelector('.slidev-page-' + m[1])) return document.querySelector('.slidev-page-' + m[1]);
    return [...document.querySelectorAll('[class*="slidev-page-"]')].find(e => /slidev-page-\d/.test(e.className) && e.getBoundingClientRect().width) || null;
  };

  const numberOf = (page) => page && (String(page.className).match(/slidev-page-(\d+)/) || [])[1];

  // Everything the viewer can see on the slide: {element: opacity, colors, own text, place}. What is not in it is invisible.
  const read = (page) => {
    const all = new Map();
    if (!page) return all;
    const S = page.getBoundingClientRect(), sc = S.width / 1920 || 1, range = document.createRange();
    const walk = (el, path, above, parent) => {
      if (SKIP.test(el.tagName)) return;
      const cs = getComputedStyle(el);
      const op = above * +cs.opacity;
      if (cs.display === 'none' || op < 0.01) return;
      const texts = [...el.childNodes].filter(c => c.nodeType === 3 && zw(c.textContent).trim());
      const svg = el instanceof SVGElement && el.tagName !== 'svg';
      const r = { el, path, parent, op: cs.visibility === 'visible' ? op : 0, text: ownText(el), color: cs.color };
      if (svg) Object.assign(r, { fill: cs.fill, stroke: cs.stroke, sw: parseFloat(cs.strokeWidth) || 0 });
      else r.bg = cs.backgroundColor;
      const border = !svg && ['Top', 'Right', 'Bottom', 'Left'].some(k => parseFloat(cs['border' + k + 'Width']) > 0 && alpha(cs['border' + k + 'Color']) > 0.05);
      r.box = svg ? SHAPE.test(el.tagName) : border || alpha(r.bg) > 0.05 || cs.backgroundImage !== 'none' || el.tagName === 'IMG';
      // Text is measured by its glyphs: a highlighted code line grows while its text stays. A box around text
      // only counts when its words changed (frame); otherwise the text tells whether it moved.
      let b = null;
      if (texts.length) {
        const q = texts.flatMap(t => { range.selectNodeContents(t); return [...range.getClientRects()]; }).filter(x => x.width);
        if (q.length) b = [Math.min(...q.map(x => x.left)), Math.min(...q.map(x => x.top)), Math.max(...q.map(x => x.right)), Math.max(...q.map(x => x.bottom))];
      } else if (r.box && !zw(el.textContent).trim()) {
        const q = el.getBoundingClientRect();
        if (q.width || q.height) b = [q.left, q.top, q.right, q.bottom];
      }
      if (r.box && !svg && !cs.display.startsWith('inline') && zw(el.textContent).trim()) {
        const q = el.getBoundingClientRect();
        r.frame = [(q.left - S.left) / sc, (q.top - S.top) / sc];
        r.full = zw(el.textContent);
      }
      r.at = b && [(b[0] - S.left) / sc, (b[1] - S.top) / sc, (b[2] - S.left) / sc, (b[3] - S.top) / sc];
      all.set(el, r);
      let i = 0;
      for (const c of el.children) walk(c, path + '/' + c.tagName + i++, op, el);
    };
    walk(page, '', 1, null);
    return all;
  };

  let run = null;
  const noteAnimation = (el, props, ms, endless) => {
    if (!run) return;
    if (endless) { run.endless.add(el); return; }
    if (!run.moves.has(el)) run.moves.set(el, {});
    const m = run.moves.get(el);
    for (const k of props) m[k] = Math.max(m[k] || 0, ms);
  };
  const readAnimations = () => {
    let running = false;
    for (const a of document.getAnimations()) {
      const el = a.effect && a.effect.target;
      if (!el || a.effect.pseudoElement || !(a.playState === 'running' || a.pending)) continue;
      const t = a.effect.getComputedTiming();
      const props = a.transitionProperty ? [a.transitionProperty]
        : [...new Set(a.effect.getKeyframes().flatMap(k => Object.keys(k)))].filter(k => !['offset', 'computedOffset', 'easing', 'composite'].includes(k)).map(k => k.replace(/[A-Z]/g, c => '-' + c.toLowerCase()));
      noteAnimation(el, props, t.duration, t.iterations === Infinity);
      if (t.iterations !== Infinity && run.page && run.page.contains(el)) running = true;
    }
    return running;
  };
  // On a busy machine a whole transition may pass between two frames; its end event still tells how long it was.
  addEventListener('transitionend', (e) => { if (!e.pseudoElement) noteAnimation(e.target, [e.propertyName], e.elapsedTime * 1000); }, true);
  addEventListener('animationend', (e) => { if (!e.pseudoElement) noteAnimation(e.target, ['*'], e.elapsedTime * 1000); }, true);

  const onMutations = (list) => {
    if (!run) return;
    for (const m of list) {
      const t = m.target;
      if (m.type === 'attributes' && t.getAttribute(m.attributeName) === m.oldValue) continue;
      run.dirty = true;
      const el = t.nodeType === 1 ? t : t.parentElement;
      if (m.type === 'attributes' && m.attributeName !== 'class') run.driven.set(el, (run.driven.get(el) || 0) + 1);
      if (run.page && run.page.contains(el) && !SKIP.test(el.tagName)) run.changed = performance.now();
    }
  };
  const tick = () => {
    const me = run;
    if (!me || me.done) return;
    const now = performance.now();
    me.page = current();
    if (readAnimations()) me.changed = now;
    me.busy = false;
    for (const el of me.page ? [me.page, ...me.page.querySelectorAll('[data-busy]')] : []) {
      if (el.hasAttribute('data-busy') && el.dataset.busy !== 'false') { me.busyEls.add(el); me.busy = true; }
    }
    if (me.dirty && now - me.sampled >= EVERY && numberOf(me.page) === me.number) {
      me.dirty = false;
      me.sampled = now;
      me.samples.push([document.timeline.currentTime, read(me.page)]);
    }
    if (me.until !== undefined && (now > me.until && !me.busy && now - me.changed > QUIET || now > me.until + MAX)) {
      me.done = true;
      me.end();
    } else requestAnimationFrame(tick);
  };

  const start = () => {
    const page = current(), now = performance.now();
    run = { page, number: numberOf(page), before: read(page), samples: [], moves: new Map(), endless: new Set(), driven: new Map(), busyEls: new Set(),
            sampled: now, changed: now, dirty: false, busy: false };
    run.watch = new MutationObserver(onMutations);
    run.watch.observe(document.body, { subtree: true, childList: true, characterData: true, attributes: true, attributeOldValue: true });
    requestAnimationFrame(tick);
  };

  const OPACITY = ['*', 'opacity', 'transform', 'translate', 'scale', 'clip-path'];
  const KIND = { color: ['*', 'color'], background: ['*', 'background-color'], fill: ['*', 'fill', 'color'], stroke: ['*', 'stroke', 'color'], 'stroke-width': ['*', 'stroke-width'] };
  const MOVE = ['transform', 'translate', 'scale', 'rotate', 'offset-distance', 'left', 'top', 'right', 'bottom', 'x', 'y', 'cx', 'cy'];
  const MOVE_SELF = [...MOVE, 'width', 'height', 'd', 'r'];

  const compare = () => {
    const { before, samples, moves, endless, driven, busyEls } = run;
    const page = run.page, out = [];
    // by number, not by element: the first page change of a deck draws every page again
    if (!page || !before.size || numberOf(page) !== run.number) return out;
    const after = read(page);
    const up = (el, f) => { for (let e = el; e && e !== page.parentElement; e = e.parentElement) if (f(e)) return true; return false; };
    const took = (el, props, self, min = MIN) => {
      const has = (e) => moves.has(e) && props.some(k => moves.get(e)[k] >= min);
      return self ? has(el) : up(el, has);
    };
    // intermediate values in the samples, for changes driven by a script
    const seen = (el, between) => {
      const t = samples.filter(([, m]) => m.has(el) && between(m.get(el))).map(x => x[0]);
      return t.length > 1 && t[t.length - 1] - t[0] >= MIN_SEEN;
    };
    const px = (c) => { const v = rgba(c); return v ? [v[0] * v[3], v[1] * v[3], v[2] * v[3], v[3] * 255] : [0, 0, 0, 0]; };
    const dist = (a, b) => a === b ? 0 : Math.max(...px(a).map((v, i) => Math.abs(v - px(b)[i])));

    // Same element before and after. One that was drawn again (v-html, a new key) is paired by its place in the tree.
    const gone = new Map();
    for (const [el, r] of before) if (!page.contains(el)) gone.set(r.path, r);
    const pairs = [];
    for (const [el, a] of after) {
      let b = before.get(el);
      if (!b && gone.has(a.path)) { b = gone.get(a.path); gone.delete(a.path); }
      pairs.push([b, a]);
    }
    const pairOf = new Map(pairs.map(([b, a]) => [a.el, b]));
    for (const [el, b] of before) if (page.contains(el) && !after.has(el)) pairs.push([b, null]);
    for (const b of gone.values()) pairs.push([b, null]);

    const codeLike = '.term-body, .shiki-magic-move-container';
    const found = new Set();
    const add = (kind, what, el, size) => {
      const key = kind + what;
      if (!found.has(key)) out.push([kind, what, short(el), size || 0]);
      found.add(key);
    };
    for (const [b, a] of pairs) {
      const r = a || b, el = r.el;
      const bo = b ? b.op : 0, ao = a ? a.op : 0;
      if (Math.max(bo, ao) < 0.05 || up(el, e => endless.has(e)) || !(r.text || r.box)) continue;
      const sameText = b && a && b.text === a.text;
      if (Math.abs(ao - bo) > 0.05) {
        // the topmost element whose opacity changed along
        let top = r;
        const side = a ? after : before;
        while (top.parent && side.has(top.parent)) {
          const p = side.get(top.parent), q = a ? pairOf.get(p.el) : after.get(p.el);
          if (Math.abs(p.op - (q ? q.op : 0)) <= 0.05) break;
          top = p;
        }
        const parent = top.parent, gains = a && !b && !before.has(el), leaves = b && !a && !page.contains(el);
        // words that replace other words, and what a terminal prints
        if ((gains || leaves) && (el.closest(codeLike) || (parent && pairOf.get(parent) && pairOf.get(parent).text !== ownText(parent)))) continue;
        if (!took(el, OPACITY, false, ao < 0.05 ? MIN_OUT : MIN) && !seen(el, m => m.op > Math.min(ao, bo) + 0.02 && m.op < Math.max(ao, bo) - 0.02)) add('snap', 'opacity of ' + name(top.el), top.el);
        continue;
      }
      if (!a || !b) continue;
      const svg = a.fill !== undefined;
      const colors = [];
      if (a.text && sameText && !svg) colors.push(['color', 'color']);
      if (!svg) colors.push(['background', 'bg']);
      if (svg && a.box && (!a.text || sameText)) colors.push(['fill', 'fill'], ['stroke', 'stroke']);
      for (const [kind, k] of colors) {
        if (dist(a[k], b[k]) <= 8 || (k === 'stroke' && !a.sw && !b.sw)) continue;
        if (!took(el, KIND[kind], kind === 'background') && !seen(el, m => dist(m[k], a[k]) > 4 && dist(m[k], b[k]) > 4)) add('snap', kind + ' of ' + name(el), el);
      }
      const drawn = (m) => alpha(m.stroke) > 0.05;
      if (svg && a.box && Math.abs(a.sw - b.sw) > 0.5 && drawn(a) && drawn(b)
          && !took(el, KIND['stroke-width']) && !seen(el, m => m.sw !== a.sw && m.sw !== b.sw)) add('snap', 'stroke-width of ' + name(el), el);

      if (bo < 0.05 || ao < 0.05 || up(el, e => busyEls.has(e))) continue;
      // something drawn again comes in with its own animation, which does not carry it from its old place
      const same = b.el === el;
      let kept = el;
      while (kept && !before.has(kept)) kept = kept.parentElement;
      const moved = (d) => {
        if (d <= 1 || same && took(el, MOVE_SELF, true) || kept && took(kept, MOVE)) return;
        if (up(el, e => (driven.get(e) || 0) > 2) && a.at && b.at && seen(el, m => m.at && [0, 1].some(i => Math.abs(m.at[i] - a.at[i]) > 1 && Math.abs(m.at[i] - b.at[i]) > 1))) return;
        const was = out.find(r => r[0] === 'shift' && r[1] === name(el) + ' moves');
        if (was) was[3] = Math.max(was[3], d);
        else add('shift', name(el) + ' moves', el, d);
      };
      if (a.frame && b.frame && a.full !== b.full) moved(Math.max(...[0, 1].map(i => Math.abs(a.frame[i] - b.frame[i]))));
      if (!a.at || !b.at || !sameText) continue;
      // bold text or a longer bar grows from its edge or its center: that edge or center has to stay
      const off = (i) => Math.min(Math.abs(a.at[i] - b.at[i]), Math.abs(a.at[i + 2] - b.at[i + 2]), Math.abs(a.at[i] + a.at[i + 2] - b.at[i] - b.at[i + 2]) / 2);
      moved(Math.max(off(0), off(1)));
    }
    return out;
  };

  const finish = async (settle) => {
    const me = run;
    await new Promise(ok => { me.end = ok; me.until = performance.now() + settle; });
    me.watch.disconnect();
    const out = compare();
    if (me.busy) out.push(['busy', 'data-busy is still set ' + (MAX + settle) / 1000 + ' s after the click', '', 0]);
    return out.map(([k, d, t, n]) => [k, n ? d + ' ' + +n.toFixed(1) + ' px' : d, t, d, n]);
  };
  // The end state as text, to compare a run with reduced motion
  const state = () => {
    const all = read(current());
    const endless = new Set(document.getAnimations().filter(a => a.effect && a.effect.getComputedTiming().iterations === Infinity).map(a => a.effect.target));
    return [...all.values()].filter(r => r.op >= 0.05 && (r.text || r.box) && !endless.has(r.el))
      .map(r => [name(r.el), r.text, r.op.toFixed(1), r.fill || '', r.stroke || '', r.bg || '', r.color, (r.at || []).map(Math.round).join(' ')]);
  };
  window.__motion = { start, finish, state };
}
"""


# Frame by frame while a click plays: the motion check above compares the state before a click with the state after
# it, so something that is wrong only in between (shows for a moment, flies to a corner and back) gets past it.
PLAY_JS = r"""
(() => {
  const QUIET = 250, MAX = 7000;
  const SKIP = /^(canvas|iframe|video|style|script|defs|marker|clippath|mask|title|desc)$/i;
  const SHAPE = /^(rect|circle|ellipse|path|line|polyline|polygon|image|use)$/i;
  const zw = (t) => String(t || '').replace(/[\u200B-\u200D\u2060\uFEFF]/g, '');
  const ownText = (el) => [...el.childNodes].filter(c => c.nodeType === 3).map(c => zw(c.textContent)).filter(t => t.trim()).join('|');
  const alpha = (c) => { const m = /rgba?\(([^)]+)\)/.exec(c || ''); if (!m) return 0; const v = m[1].split(/[, /]+/); return v.length > 3 ? +v[3] : 1; };
  const name = (el) => {
    const c = String(el.className && el.className.baseVal !== undefined ? el.className.baseVal : el.className || '').trim().split(/\s+/).filter(x => !/-off$|^off$/.test(x)).slice(0, 2).join('.');
    return el.tagName.toLowerCase() + (c ? '.' + c : '');
  };
  const current = () => {
    const m = location.hash.match(/^#\/(\d+)/);
    if (m && document.querySelector('.slidev-page-' + m[1])) return document.querySelector('.slidev-page-' + m[1]);
    return [...document.querySelectorAll('[class*="slidev-page-"]')].find(e => /slidev-page-\d/.test(e.className) && e.getBoundingClientRect().width) || null;
  };
  let run = null;
  const sample = (t) => {
    const page = run.page, S = page.getBoundingClientRect(), sc = S.width / 1920 || 1;
    const walk = (el, above) => {
      if (SKIP.test(el.tagName)) return;
      const cs = getComputedStyle(el);
      if (cs.display === 'none') return;
      const op = above * +cs.opacity;
      const text = ownText(el);
      const svg = el instanceof SVGElement && el.tagName !== 'svg';
      let box = false;
      if (!text) {
        if (svg) box = SHAPE.test(el.tagName) && (alpha(cs.stroke) > 0.05 || alpha(cs.fill) > 0.05);
        else box = alpha(cs.backgroundColor) > 0.05 || ['Top', 'Right', 'Bottom', 'Left'].some(k => parseFloat(cs['border' + k + 'Width']) > 0 && alpha(cs['border' + k + 'Color']) > 0.05);
      }
      if (text || box) {
        const q = el.getBoundingClientRect();
        const v = [t, cs.visibility === 'visible' && (q.width || q.height) ? +op.toFixed(3) : 0, Math.round((q.left - S.left) / sc), Math.round((q.top - S.top) / sc), text];
        let s = run.series.get(el);
        if (!s) run.series.set(el, s = []);
        const l = s[s.length - 1];
        if (!l || l[1] !== v[1] || l[2] !== v[2] || l[3] !== v[3] || l[4] !== v[4]) { if (l && l[0] !== run.last) s.push([run.last, l[1], l[2], l[3], l[4]]); s.push(v); }
      }
      for (const c of el.children) walk(c, op);
    };
    walk(page, 1);
    run.last = t;
  };
  // `frame`: the time the browser placed the animations at. On a busy computer this runs later than that, and a place
  // noted with the clock of the moment looks like a jump.
  const tick = (frame) => {
    const me = run;
    if (!me || me.done) return;
    const now = performance.now();
    if (me.trace) sample(Math.max(frame - me.t0, 0));
    let busy = !!me.page.querySelector('[data-busy]:not([data-busy="false"])');
    for (const a of document.getAnimations()) {
      const el = a.effect && a.effect.target;
      if (!el || !me.page.contains(el)) continue;
      if (a.effect.getComputedTiming().iterations === Infinity) { if (!me.endless.has(el)) { me.endless.add(el); for (const c of el.querySelectorAll('*')) me.endless.add(c); } }
      else if (a.playState === 'running' || a.pending) busy = true;
    }
    if (busy || me.dirty) { me.changed = now; me.dirty = false; }
    if (me.until !== undefined && (now > me.until && now - me.changed > QUIET || now > me.until + MAX)) { me.done = true; me.end(); }
    else requestAnimationFrame(tick);
  };
  const start = (trace) => {
    const page = current(), now = performance.now();
    run = { page, trace, series: new Map(), endless: new Set(), t0: document.timeline.currentTime, last: 0, changed: now, dirty: false };
    run.watch = new MutationObserver(() => { run.dirty = true; });
    run.watch.observe(page, { subtree: true, childList: true, characterData: true, attributes: true });
    if (trace) sample(0);
    requestAnimationFrame(tick);
  };
  // zigzag of the opacity: turning points that differ by more than H from the one before
  const turns = (s, H) => {
    const out = [[s[0][0], s[0][1], 0]];
    let dir = 0;
    for (let i = 1; i < s.length; i++) {
      const v = s[i][1], l = out[out.length - 1];
      if (!dir) { if (Math.abs(v - l[1]) > H) { dir = v > l[1] ? 1 : -1; out.push([s[i][0], v, i]); } }
      else if ((v - l[1]) * dir > 0) { l[0] = s[i][0]; l[1] = v; l[2] = i; }
      else if ((l[1] - v) * dir > H) { dir = -dir; out.push([s[i][0], v, i]); }
    }
    return out;
  };
  const segDist = (p, a, b) => {
    const dx = b[0] - a[0], dy = b[1] - a[1], n = dx * dx + dy * dy;
    const u = n ? Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / n)) : 0;
    return Math.hypot(p[0] - a[0] - u * dx, p[1] - a[1] - u * dy);
  };
  const analyse = () => {
    const out = [], flagged = new Map();
    const add = (el, kind, detail) => { flagged.set(el, (flagged.get(el) || '') + kind); out.push({ el, kind, name: name(el), text: zw(el.textContent).trim().replace(/\s+/g, ' ').slice(0, 30), detail }); };
    const endless = run.endless;
    for (const [el, s] of run.series) {
      if (s.length < 3 || endless.has(el)) continue;
      const z = turns(s, 0.1), first = s[0], last = s[s.length - 1];
      for (let i = 1; i < z.length - 1; i++) {
        const [t, v] = z[i];
        if (v > z[i - 1][1] && v < 0.9) add(el, 'ghost', `opacity ${z[i - 1][1].toFixed(2)} > ${v.toFixed(2)} at ${Math.round(t)} ms > ${z[i + 1][1].toFixed(2)} at ${Math.round(z[i + 1][0])} ms`);
        if (v < z[i - 1][1] && v < 0.5 && z[i - 1][1] >= 0.9 && z[i + 1][1] >= 0.9) {
          const a = s[z[i - 1][2]], b = s[z[i + 1][2]];
          const moved = Math.hypot(a[2] - b[2], a[3] - b[3]);
          if (a[4] === b[4] && moved <= 2) add(el, 'blink', `opacity 1 > ${v.toFixed(2)} at ${Math.round(t)} ms > 1 at ${Math.round(z[i + 1][0])} ms, same words, same place`);
          else if (moved > 2) add(el, 'hop', `hidden at ${Math.round(t)} ms and back ${Math.round(moved)} px away at ${Math.round(z[i + 1][0])} ms`);
        }
      }
      // place: only for something that keeps its words (typed text moves its own edge)
      if (s.some(p => p[4] !== first[4]) || endless.has(el)) continue;
      let jump = null, drift = null, from = null;
      for (let i = 1; i < s.length; i++) {
        const a = s[i - 1], b = s[i], d = Math.hypot(b[2] - a[2], b[3] - a[3]), dt = Math.max(b[0] - a[0], 1);
        if (d > 40 && d / dt > 15 && a[1] >= 0.5 && b[1] >= 0.15 && (!jump || d > jump[0])) jump = [d, a, b];
      }
      for (let i = 0; i <= s.length; i++) {
        const fading = i < s.length && s[i][1] >= 0.15 && s[i][1] <= 0.85;
        if (fading && !from) from = s[i];
        if (!fading && from) {
          const to = s[i - 1], d = Math.hypot(to[2] - from[2], to[3] - from[3]);
          if (d > 40 && to[1] !== from[1] && (!drift || d > drift[0])) drift = [d, from, to];
          from = null;
        }
      }
      // away from its place for a moment and back: the layout changed height for a few frames
      let bounce = null;
      for (let i = 1; i < s.length; i++) {
        const a = s[i - 1], b = s[i], d = Math.hypot(b[2] - a[2], b[3] - a[3]);
        if (d <= 8 || a[1] < 0.5 || b[1] < 0.5) continue;
        for (let j = i + 1; j < s.length && s[j][0] - b[0] <= 100; j++) {
          if (Math.hypot(s[j][2] - a[2], s[j][3] - a[3]) <= 2) { if (!bounce || d > bounce[0]) bounce = [d, a, b, s[j]]; break; }
        }
      }
      if (bounce) add(el, 'jump', `${Math.round(bounce[0])} px away at ${Math.round(bounce[2][0])} ms and back at ${Math.round(bounce[3][0])} ms: ${bounce[1][2]},${bounce[1][3]} > ${bounce[2][2]},${bounce[2][3]}`);
      if (jump) add(el, 'jump', `${Math.round(jump[0])} px in one frame at ${Math.round(jump[2][0])} ms while visible (opacity ${jump[1][1].toFixed(2)}): ${jump[1][2]},${jump[1][3]} > ${jump[2][2]},${jump[2][3]}`);
      if (drift) add(el, 'drift', `moves ${Math.round(drift[0])} px while it fades: ${drift[1][2]},${drift[1][3]} (opacity ${drift[1][1].toFixed(2)}, ${Math.round(drift[1][0])} ms) > ${drift[2][2]},${drift[2][3]} (${drift[2][1].toFixed(2)}, ${Math.round(drift[2][0])} ms)`);
    }
    // what moves or fades with a reported ancestor is the same finding, and so is everything that leaves and comes back together
    const together = new Map();
    return out.filter(r => { for (let e = r.el.parentElement; e; e = e.parentElement) if ((flagged.get(e) || '').includes(r.kind)) return false; return true; })
      .filter(r => {
        if (r.kind !== 'jump' || !/and back at/.test(r.detail)) return true;
        const key = r.detail.match(/at \d+ ms and back at \d+ ms/)[0], first = together.get(key);
        if (!first) { together.set(key, r); r.more = 0; return true; }
        first.more++; first.detail = first.detail.replace(/ \(and \d+ more\)$/, '') + ` (and ${first.more} more)`; return false;
      })
      .map(({ kind, name, text, detail }) => ({ kind, name, text, detail }));
  };
  const finish = async (settle) => {
    const me = run;
    await new Promise(ok => { me.end = ok; me.until = performance.now() + settle; });
    me.watch.disconnect();
    return me.trace ? { found: analyse(), frames: Math.round(me.last), els: me.series.size } : null;
  };
  window.__play = { start, finish };
})()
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


def slide_and_click(url, n):
    """Slide number and click of a deck address; n when the address holds a name instead of a number."""
    m = url.split('#/')[1].split('?')[0]
    return int(m) if m.isdigit() else n, url.split('clicks=')[1] if 'clicks=' in url else '0'


async def reduced_pass(base, chrome, settle, ends):
    """Walk the deck as a viewer with reduced motion: every step must end in the same picture as in `ends`."""
    from playwright.async_api import async_playwright
    problems = {}
    async with async_playwright() as p:
        browser = await p.chromium.launch(**({'executable_path': chrome} if chrome else {}))
        pg = await browser.new_page(viewport={'width': 1920, 'height': 1080}, reduced_motion='reduce')
        await pg.goto(base.rstrip('/') + '/#/1', wait_until='networkidle')
        await pg.evaluate("try { localStorage.setItem('deck-transition', 'none') } catch (e) {}")
        await pg.reload(wait_until='networkidle')
        await pg.evaluate(MOTION_JS)
        await pg.wait_for_timeout(settle)
        n, click = 1, '0'
        for _ in range(len(ends)):
            got, want = await pg.evaluate('__motion.state()'), ends.get((n, click), [])
            if got != want:
                odd = next((x for x in got + want if (x in got) != (x in want)), ['', ''])
                problems[(n, 'reduced', f'with reduced motion the step ends differently: {odd[0]}', odd[1][:40])] = click
            url = pg.url
            await pg.evaluate('__motion.start()')
            await pg.keyboard.press('ArrowRight')
            await pg.evaluate('(ms) => __motion.finish(ms)', settle)
            if pg.url == url:
                break
            n, click = slide_and_click(pg.url, n)
        await browser.close()
    return problems


CHUNK = 5  # slides a tab takes at a time, with --jobs


async def run(base, shots, chrome, settle, expect=None, variant='teaching', ends=None, jobs=1):
    from playwright.async_api import async_playwright
    problems = {}
    dense = {}
    motion = {}  # (slide, kind, detail without size): [text, largest size, its detail, clicks]
    maxclick = {}
    found = expect is None
    first, missing, last = 1, [], None  # first slide nobody has taken yet; slides asked for that are not there; the last one

    async def walk(browser):
        nonlocal found, first, last
        pg = await browser.new_page(viewport={'width': 1920, 'height': 1080})
        await pg.goto(base.rstrip('/') + '/#/1', wait_until='networkidle')
        await pg.evaluate("try { localStorage.setItem('deck-transition', 'none') } catch (e) {}")
        await pg.reload(wait_until='networkidle')
        await pg.evaluate(MOTION_JS)
        await pg.evaluate(PLAY_JS)
        await pg.wait_for_timeout(settle)
        n = 1
        while not missing and last is None:
            start, first = first, first + (CHUNK if jobs > 1 else 3000)
            end = first
            if n != start:
                await pg.evaluate('__motion.start()')
                await pg.evaluate("n => { location.hash = '#/' + n }", start)
                await pg.evaluate('(ms) => __motion.finish(ms)', settle)
                n = start
            while n < end:
                res = await pg.evaluate(CHECK_JS, [n, variant])
                if res is None:
                    missing.append(n)
                    break
                if not found:
                    text = await pg.evaluate("(n) => { const p = document.querySelector('.slidev-page-' + n); return p ? p.innerText : '' }", n)
                    found = expect in text
                url = pg.url
                click = slide_and_click(url, n)[1]
                maxclick[n] = max(maxclick.get(n, 0), int(click) if click.isdigit() else 0)
                for item in res:
                    if item[0] == 'dense':  # once per slide, for its fullest step
                        chars = int(item[1].split()[0])
                        if chars > dense.get(n, (0,))[0]:
                            dense[n] = (chars, click, item[1])
                        continue
                    key = (n, item[0], item[1], item[2])
                    problems.setdefault(key, click)
                if shots:
                    await pg.screenshot(path=os.path.join(shots, f's{n:03d}_{click}.png'))
                if ends is not None:
                    ends[(n, click)] = await pg.evaluate('__motion.state()')
                await pg.evaluate('__motion.start()')
                await pg.evaluate('__play.start(true)')
                await pg.keyboard.press('ArrowRight')
                moved = await pg.evaluate('(ms) => __motion.finish(ms)', settle)
                played = await pg.evaluate('(ms) => __play.finish(ms)', 0)
                if pg.url == url:
                    last = n
                    break
                was = n
                n, click = slide_and_click(pg.url, n)
                if n == was:  # a click inside the slide; a page change fades the whole slide
                    for r in (r for r in played['found'] if r['kind'] != 'hop'):
                        moved.append([r['kind'], f"{r['name']}: {r['detail']}", r['text'], r['kind'] + ' ' + r['name'], 0])
                for kind, detail, text, what, size in moved:
                    m = motion.setdefault((n, kind, what), [text, size, detail, []])
                    m[3].append(click)
                    if size > m[1]:
                        m[:3] = text, size, detail

    async with async_playwright() as p:
        kw = {'executable_path': chrome} if chrome else {}
        browser = await p.chromium.launch(**kw)
        await asyncio.gather(*(walk(browser) for _ in range(jobs)))
        await browser.close()
    # Tabs ask for slides after the last one, so a missing slide is an error only before it.
    gaps = [n for n in range(1, (last or min(missing, default=1)) + 1) if n not in maxclick]
    if last is None or gaps:
        print(f'slide {(gaps or [min(missing, default=1)])[0]}: not found', file=sys.stderr)
        return None
    for n, (_, click, detail) in dense.items():
        problems[(n, 'dense', detail, '')] = click
    for (n, kind, _), (text, _, detail, clicks) in motion.items():
        problems[(n, kind, detail, text)] = ','.join(dict.fromkeys(clicks))
    if not found:
        print(f'--expect: {expect!r} is on no slide: the server may be serving a stale build', file=sys.stderr)
        return None
    problems[('clicks',)] = maxclick
    return problems


# The words of the OUTLINE column 變化, Chinese or English; new_deck.py has the same list.
CHANGES = {'出現', '標示', '移動', '成長', '數值', '輸入', 'appear', 'mark', 'move', 'grow', 'value', 'type'}


def outline_rows(path):
    """Rows of the OUTLINE table: {slide number: (animation cell, steps cell or None, 變化 cell or None)}."""
    rows, col, scol, vcol, num = {}, None, None, None, 0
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
                vcol = next((i for i, c in enumerate(cells) if '變化' in c), None)
            continue
        if set(''.join(cells)) <= set('-: '):
            continue
        num += 1
        n = int(cells[0]) if cells[0].isdigit() else num
        steps = cells[scol] if scol is not None and scol < len(cells) else None
        change = None if vcol is None else cells[vcol] if vcol < len(cells) else ''
        rows[n] = (cells[col] if col < len(cells) else '', steps, change)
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
        cell, steps, change = rows.get(n, (None, None, None))
        has = maxclick[n] > 0
        if steps not in (None, '') and steps.isdigit() and int(steps) != maxclick[n]:
            add(n, 'steps', f'OUTLINE says {steps} click(s), the slide has {maxclick[n]}')
        low = (cell or '').lower()
        if cell is None:
            add(n, 'missing row', 'no OUTLINE row for this slide')
        elif low == 'animated':
            if not has:
                add(n, 'no click step', 'marked animated, but the slide has no click step')
            words = re.findall(r'[^、,，/／;；\s]+', change or '')
            if change is not None and (not words or any(w.lower() not in CHANGES for w in words)):
                add(n, 'change', f'變化 says "{change}", use one or more of 出現, 標示, 移動, 成長, 數值, 輸入')
        elif low.startswith('static'):
            reason = re.sub(r'^static\s*[:：]?\s*', '', cell, flags=re.I).strip()
            if not reason or reason in ('理由', '<理由>', '<reason>'):  # same test as new_deck.py --check
                add(n, 'static without reason', cell)
            if has:
                add(n, 'static with clicks', 'marked static, but the slide has click steps: update the OUTLINE')
        else:
            add(n, 'not analysed', cell or '(empty)')
    animated = sum(1 for c, *_ in rows.values() if c.lower() == 'animated')
    print(f'OUTLINE: {animated} of {len(rows)} slides animated (for information)', file=sys.stderr)
    return out


REFERENCES_URL = 'https://github.com/seanyeh77/agent-skills/blob/main/plugins/teaching-materials-style/skills/slidev-decks/references/'
WARNINGS = {'formula', 'contrast-bg', 'reference', 'dense', 'frame', 'note', 'amount'}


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
               + ': each slide alone must show the data, symbols and terms it needs; then the reading test (references/reading-test.md)')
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
    ap.add_argument('--settle', type=int, default=900, help='shortest wait after each step in ms (default 900)')
    ap.add_argument('--jobs', type=int, default=1, help='tabs that walk through the deck at the same time (default 1)')
    ap.add_argument('--json', action='store_true', help='print the problems as JSON')
    ap.add_argument('--expect', help='text that must appear on some slide (exit 2 if not: stale build)')
    ap.add_argument('--theme', action='store_true', help='also check that every accent color follows the viewer\'s choice')
    ap.add_argument('--reduced-motion', action='store_true', help='also check that every step ends the same for viewers with reduced motion')
    ap.add_argument('--outline', help='OUTLINE-<deck>.md with the per-slide animation analysis (required)')
    ap.add_argument('--variant', choices=['teaching', 'ui'], default='teaching', help='ui: the ui-design-system look, which allows shadows and rounded corners')
    ap.add_argument('--old-accent', action='append', default=[], help='an older accent the deck may still hard-code (hex), repeatable')
    a = ap.parse_args()
    if a.shots:
        os.makedirs(a.shots, exist_ok=True)
    ends = {} if a.reduced_motion else None
    try:
        problems = asyncio.run(run(a.url, a.shots, a.chrome, a.settle, a.expect, a.variant, ends, max(1, a.jobs)))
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
    if a.reduced_motion:
        try:
            problems.update(asyncio.run(reduced_pass(a.url, a.chrome, a.settle, ends)))
        except Exception as e:  # noqa: BLE001
            print(f'could not run the pass with reduced motion: {e}', file=sys.stderr)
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
