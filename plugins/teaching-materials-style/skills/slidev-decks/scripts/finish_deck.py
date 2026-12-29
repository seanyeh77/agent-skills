#!/usr/bin/env python3
"""Everything a finished Slidev deck needs, in one run.

    uv run --no-project --with playwright python finish_deck.py <slides_dir>/<deck>.md [--out DIR] [--chrome PATH]
        [--export pdf,pptx,...] [--export-only] [options of check_slides.py, such as --shots shots/
        --expect '<changed text>' --theme]

Builds the deck for a web server (dist/, or dist/<deck>/ where site/slides.json lists several decks) and, at the same
time, as one HTML file that opens without a server or network. Then, at once:
  - check_slides.py on the build, with OUTLINE-<deck>.md; check_facts.py when there is a FACTS-<deck>.json
  - every click of the one-file deck: the page number, pictures that do not load, page errors, anything but Google Fonts
    that it asks the network for (without a network the deck shows the fonts of the computer)
  - the slide search in the one-file deck: the / key, also with a Chinese input method on, Enter, Esc, arrow keys and
    the magnifier; its contents: every slide is listed, the current one marked, a number, a click on an entry and the page
    number in the footer work
Writes <deck>.html to --out (default: the slides directory), and what --export names, several with commas (default: pdf):
  pdf            <deck>.pdf; its text can be selected and searched
  png            <deck>-png/, a picture of each slide
  pptx           <deck>.pptx, a picture of each slide, with the speaker notes
  pptx-editable  <deck>-editable.pptx, with text and shapes that PowerPoint can change; it looks a little different
  md             <deck>-md/, a Markdown file with the pictures and the speaker notes
  pdf-pictures   <deck>-pictures.pdf, a picture of each slide, and one of each earlier state whose large picture the
                 next click replaces or moves (Camera)
  none
  pdf-clicks, pptx-editable-clicks   the same with one page per click: <deck>-clicks.pdf, <deck>-clicks-editable.pptx
The others show a slide once, in its last state. --export-only writes only these, without the
HTML file and without any check: for a copy in between, not for a finished deck.
--downloads DIR writes what the reader of a published deck can download, also without a check: the HTML file and every
format of slidev export (or those of --export, where html is the HTML file), folders as a .zip, and DIR/index.json, which
components/DeckDownloads.vue and scripts/downloads.mjs read. A format that fails is left out, with a warning.
Exit 1 when a check found a problem, 2 when the deck could not be built, opened or exported.

Needs in the slides directory: npm i -D vite-plugin-singlefile playwright-chromium (the second for every --export but
pdf-pictures; it need not download a browser), and the SINGLE_FILE lines of templates/slidev/vite.config.ts.
"""
import argparse
import asyncio
import base64
import functools
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
WALKERS = 3
STILL_MOVING = 6000
# --export name: what it writes, and the options of slidev export. The formats made of pictures need --per-slide: without it
# Slidev takes them from one page as tall as all slides together, and in a deck of 59 most came out blank. With it, the
# clicks do not work in hash mode (every page shows the first state), so those formats have no -clicks.
EXPORTS = {
    'pdf': ('.pdf', '--format', 'pdf', '--with-clicks=false'),
    'pdf-clicks': ('-clicks.pdf', '--format', 'pdf', '--with-clicks=true'),
    'png': ('-png', '--format', 'png', '--with-clicks=false', '--per-slide'),
    'pptx': ('.pptx', '--format', 'pptx', '--with-clicks=false', '--per-slide'),
    'pptx-editable': ('-editable.pptx', '--format', 'pptx-editable', '--with-clicks=false'),
    'pptx-editable-clicks': ('-clicks-editable.pptx', '--format', 'pptx-editable', '--with-clicks=true'),
    'md': ('-md/slides.md', '--format', 'md', '--with-clicks=false', '--per-slide'),
}
KINDS = [*EXPORTS, 'pdf-pictures']
# --downloads: in the order of the menu, with what the reader sees.
DOWNLOADS = {
    'html': '網頁檔（離線可開，可逐步播放）',
    'pdf': 'PDF（每頁一張）',
    'pdf-clicks': 'PDF（每個動畫步驟一頁）',
    'pptx': 'PowerPoint（圖片，外觀相同）',
    'pptx-editable': 'PowerPoint（可編輯，外觀略有不同）',
    'pptx-editable-clicks': 'PowerPoint（可編輯，每個動畫步驟一頁）',
    'png': '圖片（PNG，zip）',
    'md': 'Markdown（圖片與講者備註，zip）',
}
FONTS = re.compile(r'https://fonts\.(googleapis|gstatic)\.com/')
MIME = {'webp': 'webp', 'png': 'png', 'jpg': 'jpeg', 'jpeg': 'jpeg', 'gif': 'gif', 'svg': 'svg+xml', 'avif': 'avif'}

INFO_JS = r"""
import { existsSync } from 'node:fs'
import { resolve } from 'node:path'
import { pathToFileURL } from 'node:url'
import { load } from '@slidev/parser/fs'
const deck = process.env.DECK, root = process.cwd()
const data = await load({ userRoot: root, roots: [root] }, resolve(root, deck + '.md'))
const slides = data.slides.filter(s => !s.frontmatter?.hide && !s.frontmatter?.disabled).length
let single = true, exporter = true, search = null
try { import.meta.resolve('vite-plugin-singlefile') } catch { single = false }
try { import.meta.resolve('playwright-chromium') } catch { exporter = false }
if (existsSync('scripts/slide-index.mjs') && existsSync('components/SlideSearch.vue')) {
  const { buildIndex } = await import(pathToFileURL(resolve('scripts/slide-index.mjs')).href)
  search = (await buildIndex(root)).entries.filter(e => e.deck === deck).map(e => [e.no, e.title])
}
console.log('\n' + JSON.stringify({ slides, single, exporter, search }))
"""

# Resolves when nothing on slide n has changed for a quarter of a second: no phases to come, no transition, no typing.
STILL_JS = """async ([n, max]) => {
  const start = performance.now()
  let last = '', since = start
  while (performance.now() - start < max) {
    const page = document.querySelector('.slidev-page-' + n)
    const moving = document.getAnimations().filter(a => a.playState === 'running' && a.effect?.getComputedTiming().endTime !== Infinity).length
    const now = `${!!page} ${page?.innerText} ${page?.querySelectorAll('[data-busy]').length} ${moving}`
    const busy = !page || moving || page.querySelector('[data-busy]')
    if (busy || now !== last) { last = now; since = performance.now() }
    else if (performance.now() - since > 250) return true
    await new Promise(r => setTimeout(r, 40))
  }
  return false
}"""

# Broken pictures of slide n, and its visible pictures that fill at least a seventh of the slide, with their place.
PICTURES_JS = """(n) => {
  const all = [...(document.querySelector('.slidev-page-' + n)?.querySelectorAll('img') ?? [])]
  const seen = i => i.checkVisibility({ opacityProperty: true, visibilityProperty: true })
  return {
    broken: all.filter(i => i.complete && !i.naturalWidth).length,
    large: all.filter(seen).map(i => [i, i.getBoundingClientRect()]).filter(([, r]) => r.width * r.height > innerWidth * innerHeight / 7)
      .map(([i, r]) => [i.src.length, i.src.slice(-60), ...[r.x, r.y, r.width].map(Math.round)].join(' ')),
  }
}"""


def fail(text):
    print(text, file=sys.stderr)
    sys.exit(2)


def deck_info(root, deck):
    r = subprocess.run(['node', '--input-type=module', '-e', INFO_JS], cwd=root, env={**os.environ, 'DECK': deck},
                       capture_output=True, text=True)
    if r.returncode:
        fail(f'cannot read {deck}.md (npm install done?):\n{r.stderr[-1500:]}')
    return json.loads(r.stdout.strip().splitlines()[-1])


def build(root, deck, out, single):
    env = {k: v for k, v in os.environ.items() if k != 'SINGLE_FILE'}
    if single:
        env['SINGLE_FILE'] = deck
    return subprocess.Popen(['npx', '--no-install', 'slidev', 'build', f'{deck}.md', '--base', './', '--out', str(out)],
                            cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


def inline(page, public):
    """The built page with every picture of public/ that it names between quotes or in url() written into it."""
    files = sorted((p for p in public.rglob('*') if p.suffix[1:].lower() in MIME), reverse=True) if public.is_dir() else []
    for p in files:
        name = re.escape(p.relative_to(public).as_posix())
        at = re.compile(rf'(?<=["\'`(])(?:\./|/)?{name}(?=["\'`)])')
        if at.search(page):
            data = f'data:image/{MIME[p.suffix[1:].lower()]};base64,' + base64.b64encode(p.read_bytes()).decode()
            page = at.sub(lambda _: data, page)
    # the favicon and preloads point to files or to a CDN
    return re.sub(r'<link\b[^>]*\brel="(?:shortcut icon|icon|preload|modulepreload)"[^>]*>', '', page)


def pdf(pictures, path):
    """JPEG pictures of 1920 x 1080 as the pages of a PDF, 960 x 540 pt."""
    objects = [b'<< /Type /Catalog /Pages 2 0 R >>', b'']
    kids = []
    for jpg in pictures:
        n = len(objects) + 1
        kids.append(b'%d 0 R' % n)
        draw = b'960 0 0 540 0 0 cm /P Do'
        objects += [
            b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 960 540] /Contents %d 0 R '
            b'/Resources << /XObject << /P %d 0 R >> >> >>' % (n + 1, n + 2),
            b'<< /Length %d >>\nstream\n' % len(draw) + draw + b'\nendstream',
            b'<< /Type /XObject /Subtype /Image /Width 1920 /Height 1080 /ColorSpace /DeviceRGB /BitsPerComponent 8 '
            b'/Filter /DCTDecode /Length %d >>\nstream\n' % len(jpg) + jpg + b'\nendstream',
        ]
    objects[1] = b'<< /Type /Pages /Count %d /Kids [%s] >>' % (len(kids), b' '.join(kids))
    out, places = bytearray(b'%PDF-1.4\n'), []
    for i, o in enumerate(objects, 1):
        places.append(len(out))
        out += b'%d 0 obj\n' % i + o + b'\nendobj\n'
    end = len(out)
    out += b'xref\n0 %d\n0000000000 65535 f \n' % (len(objects) + 1) + b''.join(b'%010d 00000 n \n' % p for p in places)
    out += b'trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (len(objects) + 1, end)
    Path(path).write_bytes(out)


def headless_shell(chrome):
    """Playwright's small browser without a window, installed beside CHROME (a path in its cache), else CHROME.
    slidev export opens the whole deck as one page: Chrome itself takes 4 seconds for one of 44 slides and hangs from
    about 70 slides or clicks on, the headless shell opens every height at once."""
    cache = next((d.parent for d in Path(chrome).parents if re.fullmatch(r'chromium-\d+', d.name)), None)
    shells = [p for p in cache.glob('chromium_headless_shell-*/*/*') if re.fullmatch(r'(chrome-)?headless[-_]shell(\.exe)?', p.name)] if cache else []
    return str(max(shells, key=lambda p: int(p.parts[-3].rsplit('-', 1)[1]))) if shells else chrome


# slidev export waits for Playwright's "networkidle", which now and then never comes for a deck with animations in iframes
# (5 of 6 exports of one with 5 on a page), although every request has finished. Loaded before Slidev, this waits
# for the same thing itself: the page has loaded, no request is open and none started for a second.
SETTLE = '''
let chromium
try { ({ chromium } = require('node:module').createRequire(process.cwd() + '/')('playwright-chromium')) } catch {}
const launch = chromium?.launch
if (launch) chromium.launch = async function (...args) {
  const browser = await launch.apply(this, args), newContext = browser.newContext
  browser.newContext = async function (...args) {
    const context = await newContext.apply(this, args), newPage = context.newPage
    context.newPage = async function () { return watch(await newPage.call(this)) }
    return context
  }
  return browser
}
function watch(page) {
  const open = new Set(), { goto, waitForLoadState } = page
  let last = Date.now()
  const ended = (r) => { open.delete(r); last = Date.now() }
  page.on('request', (r) => {
    if (r.isNavigationRequest() && r.frame() === page.mainFrame()) open.clear() // a reload drops the others
    open.add(r)
    last = Date.now()
  })
  page.on('requestfinished', ended)
  page.on('requestfailed', ended)
  const settled = async (timeout = 30000) => {
    for (const end = Date.now() + timeout; open.size || Date.now() - last < 1000;) {
      if (Date.now() > end) throw Object.assign(new Error(`still loading: ${[...open].map(r => r.url()).slice(0, 5)}`), { name: 'TimeoutError' })
      await new Promise(done => setTimeout(done, 50))
    }
  }
  page.goto = async (url, options = {}) => {
    if (options.waitUntil !== 'networkidle') return goto.call(page, url, options)
    const response = await goto.call(page, url, { ...options, waitUntil: 'load' })
    await settled(options.timeout)
    return response
  }
  page.waitForLoadState = (state, options) => state === 'networkidle' ? settled(options?.timeout) : waitForLoadState.call(page, state, options)
  return page
}
'''


def export(root, deck, kinds, out, chrome):
    """Each kind through slidev export. Returns the number of those that failed."""
    if not chrome:      # the browser of this Playwright: the package in the slides directory needs none of its own
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            chrome = p.chromium.executable_path
    chrome = headless_shell(chrome)
    failed, settle = 0, tempfile.NamedTemporaryFile('w', prefix='finish-deck-', suffix='.cjs', encoding='utf-8')
    settle.write(SETTLE)
    settle.flush()
    env = {**os.environ, 'NODE_OPTIONS': f"{os.environ.get('NODE_OPTIONS', '')} --require {json.dumps(settle.name)}".strip()}
    for kind in kinds:
        t0, (name, *options) = time.time(), EXPORTS[kind]
        path = out / (deck + name)
        path.parent.mkdir(exist_ok=True)
        # The page loads in 3 to 10 seconds; one that did not, on a busy machine, is tried again.
        for timeout in ('60000', '120000', '120000'):
            r = subprocess.run(['npx', '--no-install', 'slidev', 'export', f'{deck}.md', *options, '--output', str(path),
                                '--executable-path', chrome, '--timeout', timeout,
                                '--wait', '300' if '--per-slide' in options else '1500'],     # for each slide, or once
                               cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            if not (r.returncode and 'TimeoutError' in r.stdout):
                break
        written = path.exists() and path.stat().st_mtime > t0 - 1
        if r.returncode or not written:
            failed += 1
            print(f'{r.stdout[-3000:]}\nexport {kind} failed', file=sys.stderr)
        else:
            print(f'{path} ({kind}, {time.time() - t0:.0f} s)', flush=True)
            if 'editable' in kind:      # what Slidev left out, and the fonts that the reader needs
                print('\n'.join(re.findall(r'(?m)^  (?=\S)(?!Slidev|theme|css engine|entry|✓|●).*(?:\n    .*)*', r.stdout)), flush=True)
    settle.close()
    return failed


def slide_no(url):
    m = re.search(r'#/(\d+)', url)
    return int(m[1]) if m else 0


async def open_deck(browser, url, problems, **size):
    page = await browser.new_page(**size)
    # Slidev asks to keep the screen on, which a page without a window of its own may not.
    page.on('pageerror', lambda e: 'Wake Lock' in str(e) or problems.append(f'slide {slide_no(page.url)}: page error: {str(e)[:160]}'))

    async def network(route):
        if FONTS.match(route.request.url):  # the look asks for them, and the PDF needs them
            return await route.continue_()
        problems.append(f'asks the network for {route.request.url[:120]}')
        await route.abort()
    await page.route(re.compile(r'^https?:'), network)
    await page.add_init_script("try { localStorage.setItem('deck-transition', 'none') } catch (e) {}")
    await page.goto(url)
    await page.wait_for_selector('.slidev-page', state='attached')
    return page


async def moved_from(page, url):
    """Does the address change within 1.5 s? The last state of the last slide has nowhere to go."""
    from playwright.async_api import TimeoutError as Late
    try:
        await page.wait_for_function('u => location.href !== u', arg=url, timeout=1500)
        return True
    except Late:
        return False


async def walk(browser, url, slides, todo, problems, shots):
    page = await open_deck(browser, url + '#/1', problems, viewport={'width': 960, 'height': 540}, device_scale_factor=2)
    states = 0
    while todo:
        n = todo.pop(0)
        await page.evaluate("n => { location.hash = '#/' + n }", n)
        kept, before = [], None
        for click in range(200):
            if not await page.evaluate(STILL_JS, [n, STILL_MOVING]):
                problems.append(f'slide {n} click {click}: still changes after {STILL_MOVING // 1000} s')
            states += 1
            pictures = await page.evaluate(PICTURES_JS, n)
            if pictures['broken']:
                problems.append(f"slide {n} click {click}: {pictures['broken']} picture(s) do not load")
            if shots is not None:
                shot = await page.screenshot(type='jpeg', quality=92)
                if before and set(before[1]) - set(pictures['large']):
                    kept.append(before[0])
                before = shot, pictures['large']
            at = page.url
            await page.keyboard.press('ArrowRight')
            moved = await moved_from(page, at)
            if moved and slide_no(page.url) == n:
                continue
            want = min(n + 1, slides)
            if slide_no(page.url) != want:
                problems.append(f'slide {n} click {click}: the next slide should be {want}, the page shows {slide_no(page.url)}')
            break
        if shots is not None:
            shots[n] = [*kept, before[0]]
    await page.close()
    return states


async def search(browser, url, entries, slides, problems):
    from playwright.async_api import TimeoutError as Late
    page = await open_deck(browser, url + '#/1', problems, viewport={'width': 1920, 'height': 1080})
    dialog = page.locator('dialog.ss-dialog[open]')

    async def after(how, action, opened=True):
        try:
            await action
            await dialog.wait_for(state='visible' if opened else 'hidden', timeout=3000)
            # the page hears of the closing a moment after it: wait by the page's own clock, which a busy machine slows
            await page.evaluate('() => new Promise(r => requestAnimationFrame(() => setTimeout(r, 100)))')
            return True
        except Late:
            problems.append(f"search: {how} does not {'open' if opened else 'close'} it")
            return False

    press = page.keyboard.press
    await page.evaluate(STILL_JS, [1, STILL_MOVING])
    if not await after('/', press('/')):
        return
    await after('Esc', press('Escape'), False)
    for key in ('ㄥ', 'Process'):  # what the browser reports for / with a Chinese input method on
        typed = page.evaluate("key => { document.body.dispatchEvent(new KeyboardEvent('keydown', "
                              "{ key, code: 'Slash', bubbles: true, cancelable: true })) }", key)
        if await after(f'/ with a Chinese input method ({key})', typed):
            await after('Esc', press('Escape'), False)
    # a slide in the middle, so that the arrow keys have somewhere to go afterwards
    titled = sorted((e for e in entries if e[1] and 1 < e[0] < slides), key=lambda e: abs(e[0] - slides / 2))
    if titled:
        no, title = titled[0]
        await after('/', press('/'))
        await page.locator('.ss-field input').fill(title)
        try:
            await page.locator('.ss-opt', has_text=f'第 {no} 頁').first.wait_for(timeout=3000)
            first = int(re.search(r'第 (\d+) 頁', await page.locator('.ss-opt').first.inner_text())[1])
            await after('Enter', press('Enter'), False)
            await page.wait_for_function("n => +location.hash.match(/\\d+/)?.[0] === n", arg=first, timeout=3000)
        except Late:
            problems.append(f'search: "{title}" does not lead to slide {no}')
        await page.evaluate(STILL_JS, [slide_no(page.url), STILL_MOVING])
        await after('/', press('/'))
        at = page.url
        await press('ArrowRight')
        await page.wait_for_timeout(400)
        if page.url != at:
            problems.append('search: an arrow key in the dialog changes the slide')
        await after('Esc', press('Escape'), False)
        at = page.url
        await press('ArrowRight')
        if not await moved_from(page, at):
            problems.append('search: the arrow keys do nothing after the dialog was closed')
    await contents(page, entries, slides, after, problems)
    # the nav bar appears for the mouse in the bottom left corner
    icon = page.locator('.ss-icon:visible').first
    for _ in range(3):  # a busy machine can miss one movement
        await page.mouse.move(300, 900)
        await page.mouse.move(20, 1062)
        try:
            await icon.wait_for(timeout=2000)
            await after('the magnifier', icon.click(timeout=3000))
            break
        except Late:
            pass
    else:
        problems.append('search: no magnifier in the nav bar')
    await page.close()


async def contents(page, entries, slides, after, problems):
    """What the dialog shows before anything is typed."""
    from playwright.async_api import TimeoutError as Late
    press, options = page.keyboard.press, page.locator('.is-toc .ss-opt')

    async def leads_to(how, no, action):
        await after(how, action, False)
        try:
            await page.wait_for_function("n => +location.hash.match(/\\d+/)?.[0] === n", arg=no, timeout=3000)
        except Late:
            problems.append(f'search: {how} leads to slide {slide_no(page.url)}, not {no}')
        await page.evaluate(STILL_JS, [slide_no(page.url), STILL_MOVING])

    if not entries:
        problems.append('search: the index has no slide of this deck: add the deck to slides.json (references/publish.md)')
        return
    if not await after('/', press('/')):
        return
    try:
        await options.first.wait_for(timeout=3000)
    except Late:
        problems.append('search: no contents before something is typed; copy components/SlideSearch.vue again '
                        '(references/wiring.md)')
        await after('Esc', press('Escape'), False)
        return
    listed = [int(n) for n in await page.locator('.is-toc .ss-no').all_inner_texts()]
    if listed != sorted(e[0] for e in entries):
        problems.append(f'search: the contents list slides {listed}, the deck has {len(entries)}')
    marked = await page.locator('.is-toc .ss-opt[aria-selected=true] .ss-no').all_inner_texts()
    if marked != [str(slide_no(page.url))]:
        problems.append(f'search: the contents mark slide {marked}, not {slide_no(page.url)}')
    await page.locator('.ss-field input').fill(str(slides))
    await leads_to(f'{slides} and Enter', slides, press('Enter'))
    number = page.locator('.tb-toc:visible').first
    if not await number.count():
        print('search: no page number that opens it (.tb-toc of slide-top.vue), not tested')
    if not (await number.count() and await after('the page number', number.click(timeout=3000))):
        await after('/', press('/'))
    await leads_to('a click on the first entry', listed[0], options.first.click(timeout=3000))


async def look(path, info, chrome, shots):
    from playwright.async_api import async_playwright
    problems, todo = [], list(range(1, info['slides'] + 1))
    url = path.resolve().as_uri()
    async with async_playwright() as p:
        browser = await p.chromium.launch(**({'executable_path': chrome} if chrome else {}))
        jobs = [walk(browser, url, info['slides'], todo, problems, shots) for _ in range(min(WALKERS, info['slides']))]
        if info['search'] is not None:
            jobs.append(search(browser, url, info['search'], info['slides'], problems))
        done = await asyncio.gather(*jobs)
        await browser.close()
    return sum(n or 0 for n in done), list(dict.fromkeys(problems))


def one_file(root, deck, out, tmp):
    """<deck>.html in out. False when it could not be built."""
    b = build(root, deck, tmp / 'one', True)
    log = b.communicate()[0]
    if b.returncode:
        print(f'{log[-3000:]}\nthe build (one file) failed', file=sys.stderr)
        return False
    (out / f'{deck}.html').write_text(inline((tmp / 'one' / 'index.html').read_text(encoding='utf-8'), root / 'public'), encoding='utf-8')
    return True


def downloads(root, deck, kinds, out, chrome, single):
    """The files for the reader and index.json. Returns the formats that are missing."""
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    files, missing = [], []
    for kind in (k for k in DOWNLOADS if k in kinds):
        if kind == 'html':
            with tempfile.TemporaryDirectory(prefix='finish-deck-') as tmp:
                done, path = single and one_file(root, deck, out, Path(tmp)), out / f'{deck}.html'
        else:
            done, path = not export(root, deck, [kind], out, chrome), out / (deck + EXPORTS[kind][0])
        folder = out / f'{deck}-{kind}'
        if done and kind in ('png', 'md'):
            path = Path(shutil.make_archive(str(folder), 'zip', out, folder.name))
        if kind in ('png', 'md'):
            shutil.rmtree(folder, ignore_errors=True)
        if done:
            files.append({'file': path.name, 'label': DOWNLOADS[kind], 'size': path.stat().st_size})
        else:
            path.unlink(missing_ok=True)
            missing.append(kind)
    (out / 'index.json').write_text(json.dumps(files, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    if missing:
        print(f"{'::warning::' if os.environ.get('GITHUB_ACTIONS') else ''}{deck}: no download of {', '.join(missing)}, see above", flush=True)
    return missing


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('deck', type=Path, help='<slides_dir>/<deck>.md')
    ap.add_argument('--out', type=Path, help='folder for what it writes (default: the slides directory)')
    ap.add_argument('--chrome', help='path to a Chrome or Chromium binary')
    ap.add_argument('--export', help='what to write beside the HTML file, see above (default: pdf)')
    ap.add_argument('--export-only', action='store_true', help='no HTML file and no check')
    ap.add_argument('--downloads', type=Path, metavar='DIR', help='only the files for the reader of a published deck')
    ap.add_argument('--no-pdf', dest='export', action='store_const', const='none', help=argparse.SUPPRESS)
    args, extra = ap.parse_known_args()
    args.export = args.export or (','.join(DOWNLOADS) if args.downloads else 'pdf')
    known = list(DOWNLOADS) if args.downloads else KINDS
    if args.downloads and (extra or args.export_only):
        ap.error('--downloads checks nothing and takes no option of the checker')
    kinds = list(dict.fromkeys(k for k in args.export.replace(' ', '').split(',') if k not in ('', 'none')))
    if unknown := [k for k in kinds if k not in known]:
        ap.error(f"--export: no {', '.join(unknown)}; it knows {', '.join(known)}, none")
    walked_pdf = 'pdf-pictures' in kinds
    kinds = [k for k in kinds if k != 'pdf-pictures']
    if args.export_only and (walked_pdf or not kinds or extra):
        ap.error('--export-only needs an --export other than none and pdf-pictures, and takes no option of the checker')
    file = args.deck.resolve()
    if not file.is_file():
        fail(f'{file} does not exist')
    try:
        import playwright.async_api  # noqa: F401  asked before the build, which takes a while
    except ImportError:
        fail('needs Playwright: uv run --no-project --with playwright python finish_deck.py ...')
    root, deck, t0 = file.parent, file.stem, time.time()
    single_ready = any('SINGLE_FILE' in c.read_text(encoding='utf-8') for c in root.glob('vite.config.*'))
    out = (args.out or root).resolve()
    if not args.downloads:
        out.mkdir(parents=True, exist_ok=True)
    info = deck_info(root, deck)
    if args.downloads:
        if not (info['single'] and single_ready):
            print('html needs vite-plugin-singlefile and the SINGLE_FILE lines of templates/slidev/vite.config.ts', file=sys.stderr)
        if not info['exporter']:
            print('the other formats need playwright-chromium in the slides directory', file=sys.stderr)
        missing = downloads(root, deck, kinds, args.downloads.resolve(), args.chrome, info['single'] and single_ready)
        print(f'{args.downloads}: {len(kinds) - len(missing)} of {len(kinds)} formats in {time.time() - t0:.0f} s')
        return 2 if missing == [k for k in DOWNLOADS if k in kinds] else 0
    if kinds and not info['exporter']:
        fail(f'--export {",".join(kinds)} needs one more package: cd {root} && PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 npm i -D '
             'playwright-chromium (without it: --export pdf-pictures or none)')
    if args.export_only:
        failed = export(root, deck, kinds, out, args.chrome)
        print('nothing was checked')
        return 2 if failed else 0
    if not info['single']:
        fail(f'needs one more package: cd {root} && npm i -D vite-plugin-singlefile')
    if not single_ready:
        fail(f"vite.config.* does not read SINGLE_FILE: add the lines of {HERE.parent / 'templates/slidev/vite.config.ts'}")
    several = any((root / f).is_file() for f in ('site/slides.json', 'slides.json'))
    dist = root / 'dist' / deck if several else root / 'dist'
    with tempfile.TemporaryDirectory(prefix='finish-deck-') as tmp:
        tmp = Path(tmp)
        builds = [('site', build(root, deck, dist, False)), ('one file', build(root, deck, tmp / 'one', True))]
        for name, log, code in [(name, b.communicate()[0], b.returncode) for name, b in builds]:
            if code:
                fail(f'{log[-3000:]}\nthe build ({name}) failed')
        page = out / f'{deck}.html'
        page.write_text(inline((tmp / 'one' / 'index.html').read_text(encoding='utf-8'), root / 'public'), encoding='utf-8')
        print(f'built in {time.time() - t0:.0f} s: {dist}/, {page} ({page.stat().st_size / 1e6:.1f} MB)', flush=True)

        server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Quiet, directory=str(dist)))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        outline = next((p for p in (root / f'OUTLINE-{deck}.md', root.parent / f'OUTLINE-{deck}.md') if p.is_file()), None)
        commands = [[str(HERE / 'check_slides.py'), f'http://127.0.0.1:{server.server_port}/', *(['--outline', str(outline)] if outline else []),
                     *(['--chrome', args.chrome] if args.chrome else []), '--jobs', str(WALKERS), *extra]]
        if any((d / f'FACTS-{deck}.json').is_file() for d in (root, root.parent)):
            commands.append([str(HERE / 'check_facts.py'), str(root), deck])
        logs = [open(tmp / f'log{i}', 'w+', encoding='utf-8') for i in range(len(commands))]
        checks = [subprocess.Popen([sys.executable, *c], stdout=log, stderr=subprocess.STDOUT) for c, log in zip(commands, logs)]
        shots = {} if walked_pdf else None
        try:
            states, problems = asyncio.run(look(page, info, args.chrome, shots))
        except BaseException:
            for c in checks:
                c.kill()
            raise
        walked = time.time() - t0
        codes = [c.wait() for c in checks]
        print(f'one-file deck walked after {walked:.0f} s, checks done after {time.time() - t0:.0f} s')
        server.shutdown()
        for c, log in zip(commands, logs):
            log.seek(0)
            print(f'\n{Path(c[0]).name}\n{log.read().rstrip()}')
            log.close()
    print(f"\none-file deck: {info['slides']} slides, {states} states, "
          f"{'search tested' if info['search'] is not None else 'no slide search in this deck'}, {len(problems)} problem(s)")
    for p in problems:
        print(f'  {p}')
    if shots:
        pictures = [s for n in sorted(shots) for s in shots[n]]
        pdf(pictures, out / f'{deck}-pictures.pdf')
        print(f'{out / deck}-pictures.pdf: {len(pictures)} pages')
    failed = export(root, deck, kinds, out, args.chrome) if kinds else 0    # after the checks, which measure time
    print(f'{time.time() - t0:.0f} s')
    return 2 if 2 in codes or failed else int(any(codes) or bool(problems))


if __name__ == '__main__':
    sys.exit(main())
