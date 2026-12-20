// Search index of the decks in this folder: one entry per slide with its page number, title,
// chapter and plain text. vite.config.ts serves it to the search dialog (components/SlideSearch.vue)
// as the module virtual:slide-index; copy it to scripts/slide-index.mjs (new_deck.py does).
// Which decks: those of site/slides.json ([{ "title", "path": "<deck>/" }], the list a repo of several
// decks keeps for its landing page, references/publish.md) when it exists; otherwise every top-level
// <deck>.md that starts with headmatter, except BRIEF-, OUTLINE-, NOTES- and FACTS- files and README.
// A deck's title is the title of its headmatter: the dialog compares it with the open deck's title.
// Run `node scripts/slide-index.mjs` to print a summary and the slides that have no title.
import { existsSync, readdirSync, readFileSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { load } from '@slidev/parser/fs'

// Frontmatter keys that hold settings, not words a reader would search for.
const SETTINGS = new Set(['layout', 'chapter', 'kind', 'clicks', 'src', 'answer', 'number', 'corner', 'transition', 'level', 'hide', 'disabled', 'class'])
const BODY_MAX = 1200
const PLANNING = /^(BRIEF|OUTLINE|NOTES|FACTS)-|^README/i

// Words of a slide's source: tag names, attribute names, markdown marks and TeX commands removed,
// the words inside attribute values and TeX kept.
export function plainText(src) {
  return src
    .replace(/<!--[\s\S]*?-->/g, ' ')
    .replace(/<\/?[A-Za-z][\w-]*/g, ' ')
    .replace(/\/?>/g, ' ')
    .replace(/[:@#]?[\w-]+(?==["'])/g, ' ')
    .replace(/\\text\{([^}]*)\}/g, '$1')
    .replace(/\\[A-Za-z]+/g, ' ')
    .replace(/::\w+::/g, ' ')
    .replace(/[=*_`$|{}[\]"'#>~]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
}

function strings(value) {
  if (typeof value === 'string') return [value]
  if (Array.isArray(value)) return value.flatMap(strings)
  if (value && typeof value === 'object') return Object.values(value).flatMap(strings)
  return []
}

// [{ deck, title }]: deck is the file name without .md and the folder the deck is built into.
export function listDecks(root) {
  const site = join(root, 'site', 'slides.json')
  if (existsSync(site))
    return JSON.parse(readFileSync(site, 'utf8')).map(d => ({ deck: d.path.replace(/\/$/, ''), title: d.title }))
  return readdirSync(root)
    .filter(f => f.endsWith('.md') && !PLANNING.test(f) && /^\uFEFF?---/.test(readFileSync(join(root, f), 'utf8')))
    .sort()
    .map(f => ({ deck: f.slice(0, -3), title: '' }))
}

export async function buildIndex(root) {
  const entries = []
  const files = []
  for (const { deck, title } of listDecks(root)) {
    const data = await load({ userRoot: root, roots: [root] }, resolve(root, `${deck}.md`))
    files.push(...Object.keys(data.markdownFiles || {}))
    const deckTitle = String(data.headmatter?.title || title || deck)
    let no = 0
    for (const slide of data.slides) {
      const fm = slide.frontmatter || {}
      if (fm.hide || fm.disabled) continue
      no += 1
      const slideTitle = plainText(String(slide.title || fm.term || fm.question || ''))
      // the first slide's frontmatter is the deck's headmatter: of its settings only the subtitle is words
      const extra = no === 1
        ? strings(fm.subtitle)
        : Object.entries(fm).filter(([k]) => !SETTINGS.has(k) && k !== 'title' && k !== 'term').flatMap(([, v]) => strings(v))
      const body = plainText([...extra, slide.content || ''].join(' ')).slice(0, BODY_MAX)
      entries.push({ deck, deckTitle, no, title: slideTitle, chapter: fm.chapter || '', body })
    }
  }
  return { entries, files }
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const { entries } = await buildIndex(join(dirname(fileURLToPath(import.meta.url)), '..'))
  const untitled = entries.filter(e => !e.title)
  console.log(`${entries.length} slides, ${untitled.length} without a title, ${JSON.stringify(entries).length} bytes`)
  for (const e of untitled) console.log(`  untitled: ${e.deck} ${e.no}`)
}
