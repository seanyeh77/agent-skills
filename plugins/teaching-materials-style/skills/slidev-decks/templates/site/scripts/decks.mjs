// The decks of this folder, one name per line (see listDecks in slide-index.mjs).
//   node scripts/decks.mjs                 every deck
//   node scripts/decks.mjs changed BASE    the decks that differ from the git revision BASE, uncommitted work included;
//                                          a change in a shared file (component, layout, style ...) means every deck
import { execFileSync } from 'node:child_process'
import { readFileSync, realpathSync } from 'node:fs'
import { dirname, join, relative, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { load } from '@slidev/parser/fs'
import { listDecks } from './slide-index.mjs'

const PLANNING = /^(?:BRIEF|OUTLINE|NOTES|FACTS)-(.+)\.(?:md|json)$/

/** files: absolute paths. { decks: changed ones, shared: files that reach every deck } */
export async function changed(root, files) {
  const names = listDecks(root).map(d => d.deck), pages = {}, motion = []
  for (const deck of names) {
    const data = await load({ userRoot: root, roots: [root] }, resolve(root, `${deck}.md`))
    const own = Object.keys(data.markdownFiles || {}).map(f => resolve(f))
    for (const f of own) (pages[f] ??= []).push(deck)
    if (own.some(f => readFileSync(f, 'utf8').includes('<MotionCanvas'))) motion.push(deck)
  }
  const decks = new Set(), shared = []
  for (const file of files) {
    const rel = relative(root, file), outside = rel.startsWith('..')
    const plan = rel.replace(/^\.\.\//, '').match(PLANNING)?.[1]
    if (pages[file]) pages[file].forEach(d => decks.add(d))
    else if (plan) names.includes(plan) && decks.add(plan)
    else if (/^(\.\.\/)?motion\//.test(rel)) motion.forEach(d => decks.add(d))
    else if (!outside && !/^site\/|^README|^\.git|^\.github\//.test(rel)) shared.push(rel)
  }
  return { decks: shared.length ? names : names.filter(d => decks.has(d)), shared }
}

if (process.argv[1] && realpathSync(process.argv[1]) === realpathSync(fileURLToPath(import.meta.url))) {
  const root = realpathSync(join(dirname(fileURLToPath(import.meta.url)), '..')), [mode, base] = process.argv.slice(2)
  if (!mode) for (const d of listDecks(root)) console.log(d.deck)
  else if (mode === 'changed' && base) {
    const git = (cwd, ...a) => {
      try { return execFileSync('git', ['-C', cwd, '-c', 'core.quotePath=false', ...a], { encoding: 'utf8' }).split('\n').filter(Boolean) }
      catch { process.exit(2) } // git has said why
    }
    const [top] = git(root, 'rev-parse', '--show-toplevel'), [from] = git(top, 'merge-base', base, 'HEAD')
    const files = [...git(top, 'diff', '--name-only', '--no-renames', from), ...git(top, 'ls-files', '--others', '--exclude-standard')]
    const { decks, shared } = await changed(root, files.map(f => join(top, f)))
    if (shared.length) console.error(`Shared files changed, so every deck is checked: ${shared.join(' ')}`)
    for (const d of decks) console.log(d)
  } else { console.error('usage: decks.mjs [changed BASE]'); process.exit(2) }
}
