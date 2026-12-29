// After build-all.mjs: the files that a reader can download, for every deck in dist/<deck>/downloads/, and their links on
// the landing page below each deck (<a class="deck" href="<path>">). Build with VITE_DOWNLOADS=1, then the decks have a
// download menu too.
// site/slides.json: "downloads": ["pdf", "pptx"] chooses the formats of one deck, [] none (default: every one, see
// finish_deck.py). JOBS: decks at the same time (default: 3, or one per CPU; most of the time is waiting). PY: Python with Playwright.
// CHROME: Chrome or Chromium binary (default: the one of that Playwright, which is much faster).
import { spawn } from 'node:child_process'
import { existsSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { cpus } from 'node:os'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = join(dirname(fileURLToPath(import.meta.url)), '..')
const [py, ...pyArgs] = (process.env.PY || 'uv run --no-project --with playwright python').split(' ')
const jobs = Number(process.env.JOBS) || Math.min(3, cpus().length)
const decks = JSON.parse(readFileSync(join(root, 'site', 'slides.json'), 'utf8')).map(d => ({ ...d, deck: d.path.replace(/\/$/, '') }))
let failed = 0

const make = ({ deck, downloads }) => new Promise((done) => {
  const out = join('dist', deck, 'downloads')
  rmSync(join(root, out), { recursive: true, force: true })
  if (downloads && !downloads.length) return done()
  let said = ''
  const p = spawn(py, [...pyArgs, 'scripts/finish_deck.py', `${deck}.md`, '--downloads', out,
    ...(process.env.CHROME ? ['--chrome', process.env.CHROME] : []), ...(downloads ? ['--export', downloads.join(',')] : [])], { cwd: root })
  for (const s of [p.stdout, p.stderr]) s.on('data', d => said += d)
  p.on('error', (e) => { said += e.message })
  p.on('close', (code) => {
    if (code) failed++
    console.log(`${said.trimEnd()}\n`)
    done()
  })
})
const [first, ...rest] = decks
await make(first) // alone: it fills the cache of vite, which the others share
await Promise.all(Array.from({ length: jobs }, async () => { while (rest.length) await make(rest.shift()) }))

const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c])
const mb = n => n < 1e5 ? `${Math.ceil(n / 1e3)} KB` : `${(n / 1e6).toFixed(1)} MB`
const index = join(root, 'dist', 'index.html')
let page = readFileSync(index, 'utf8').replace(/<details class="files">.*?<\/details>|<style id="files">.*?<\/style>\n/gs, '') // of a run before
for (const { deck, path, title } of decks) {
  const list = join(root, 'dist', deck, 'downloads', 'index.json')
  const files = existsSync(list) ? JSON.parse(readFileSync(list, 'utf8')) : []
  if (!files.length) continue
  const at = page.indexOf('</a>', page.indexOf(`class="deck" href="${esc(path)}"`))
  if (!page.includes(`class="deck" href="${esc(path)}"`)) { console.error(`the landing page has no <a class="deck" href="${path}">`); failed++; continue }
  const links = files.map(f => `<li><a href="${esc(`${path}downloads/${encodeURIComponent(f.file)}`)}" download>${esc(f.label)}</a> <span>${mb(f.size)}</span></li>`)
  page = `${page.slice(0, at + 4)}<details class="files"><summary aria-label="下載 ${esc(title)}">下載</summary><ul>${links.join('')}</ul></details>${page.slice(at + 4)}`
}
page = page.replace('</head>', () => `<style id="files">
  .files { border: 1.5px solid var(--line, #e2dfdc); border-top: 0; background: var(--surface, #fff); font-size: 14px; }
  .files summary { padding: 8px 24px; cursor: pointer; color: var(--teal, #027874); font-weight: 600; }
  .files summary:focus-visible, .files a:focus-visible { outline: 2px solid var(--teal, #027874); outline-offset: -2px; }
  .files ul { list-style: none; margin: 0; padding: 0 24px 12px; }
  .files li { display: flex; justify-content: space-between; gap: 16px; padding: 4px 0; }
  .files li a { color: inherit; }
  .files li span { color: var(--mut, #6d645a); white-space: nowrap; }
</style>
</head>`)
writeFileSync(index, page)
console.log(failed ? `${failed} deck(s) without downloads, see above` : 'downloads ready')
process.exitCode = failed ? 1 : 0
