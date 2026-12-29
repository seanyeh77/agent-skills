// Build every deck and the landing page into dist/:
//   dist/          site/, with the list of decks from site/slides.json written into index.html at <!-- decks -->
//   dist/<deck>/   one folder per deck, so that a search result in one deck can open another
// Motion Canvas animations (motion/ here or beside this folder) are built first and copied to public/motion/.
// BASE is the URL path of the site; the default ./ works in any folder of any host.
import { execFileSync } from 'node:child_process'
import { cpSync, existsSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { listDecks } from './slide-index.mjs'

const root = join(dirname(fileURLToPath(import.meta.url)), '..')
const base = process.env.BASE || './'
const run = (cmd, args, cwd = root, env = process.env) => execFileSync(cmd, args, { cwd, env, stdio: 'inherit' })
const list = JSON.parse(readFileSync(join(root, 'site', 'slides.json'), 'utf8'))
// no download menu (VITE_DOWNLOADS, see downloads.mjs) in a deck that offers nothing
const none = deck => list.some(d => d.path.replace(/\/$/, '') === deck && d.downloads?.length === 0)
const dist = join(root, 'dist')

rmSync(dist, { recursive: true, force: true })
const motion = [join(root, 'motion'), join(root, '..', 'motion')].find(d => existsSync(join(d, 'package.json')))
if (motion) {
  run('npm', ['run', 'build'], motion)
  rmSync(join(root, 'public', 'motion'), { recursive: true, force: true })
  cpSync(join(motion, 'dist'), join(root, 'public', 'motion'), { recursive: true })
}
for (const { deck } of listDecks(root))
  run('npx', ['slidev', 'build', `${deck}.md`, '--base', base === './' ? base : `${base}${deck}/`, '--out', `dist/${deck}`],
    root, none(deck) ? { ...process.env, VITE_DOWNLOADS: '' } : process.env)

cpSync(join(root, 'site'), dist, { recursive: true })
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c])
const items = list.map((d, i) =>
  `<li><a class="deck" href="${esc(d.path)}"><span class="n">${esc(d.label ?? String(i + 1).padStart(2, '0'))}</span><span class="t">${esc(d.title)}</span>${d.description ? `<span class="d">${esc(d.description)}</span>` : ''}</a></li>`)
const index = join(dist, 'index.html')
writeFileSync(index, readFileSync(index, 'utf8').replace('<!-- decks -->', () => items.join('\n    ')))
console.log('dist/ ready')
