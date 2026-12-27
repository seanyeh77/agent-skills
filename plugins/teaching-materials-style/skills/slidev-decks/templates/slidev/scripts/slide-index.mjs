// Search index of the decks in this folder: one entry per slide with its page number, title,
// chapter and plain text. slideIndex(), a plugin in vite.config.ts, serves it to the search dialog
// (components/SlideSearch.vue) as the module virtual:slide-index.
// Which decks: those of site/slides.json or slides.json ([{ "title", "path": "<deck>/" }], the list a repo
// of several decks keeps for its landing page) that have a <deck>.md here; without a list, every top-level
// <deck>.md that starts with headmatter, except BRIEF-, OUTLINE-, NOTES- and FACTS- files and README.
// Run `node scripts/slide-index.mjs` to print a summary and the slides that have no title.
import { existsSync, readdirSync, readFileSync } from 'node:fs'
import { basename, dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { load } from '@slidev/parser/fs'

// Frontmatter keys that hold settings, not words a reader would search for.
const SETTINGS = new Set(['layout', 'chapter', 'kind', 'clicks', 'src', 'answer', 'number', 'corner', 'transition', 'level', 'hide', 'disabled', 'class'])
const BODY_MAX = 1200
const PLANNING = /^(BRIEF|OUTLINE|NOTES|FACTS)-|^README/i

// The data of a component without its key names (src:, alt:), line breaks and runs of three or more numbers (coordinates).
function dataWords(data) {
  return data
    .replace(/([{,]\s*)\w+:/g, '$1')
    .replace(/\\n/g, ' ')
    .replace(/-?[\d.]+(?:\s*,\s*-?[\d.]+){2,}/g, ' ')
}

// Words of a slide's source: tag names, attribute names, markdown marks and TeX commands removed,
// the words inside attribute values and TeX kept. Picture files and class names are no words.
export function plainText(src) {
  return src
    .replace(/<!--[\s\S]*?-->/g, ' ')
    .replace(/[\w./-]+\.(?:webp|png|jpe?g|gif|svg|avif)\b/gi, ' ')
    .replace(/\sclass="[^"]*"/g, ' ')
    .replace(/(\s(?::|v-bind:)[\w-]+=)"([^"]*)"/g, (_, name, data) => `${name}"${dataWords(data)}"`)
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
  const list = [join(root, 'site', 'slides.json'), join(root, 'slides.json')].find(f => existsSync(f))
  if (list) {
    const decks = JSON.parse(readFileSync(list, 'utf8'))
      .map(d => ({ deck: basename(d.path), title: d.title }))
      .filter(d => existsSync(join(root, `${d.deck}.md`)))
    if (decks.length) return decks
  }
  return readdirSync(root)
    .filter(f => f.endsWith('.md') && !PLANNING.test(f) && /^\uFEFF?---/.test(readFileSync(join(root, f), 'utf8')))
    .sort()
    .map(f => ({ deck: f.slice(0, -3), title: '' }))
}

// only: the index of that deck alone, for a one-file deck, which cannot open the others.
export async function buildIndex(root, only = '') {
  const entries = []
  const files = []
  for (const { deck, title } of listDecks(root)) {
    if (only && deck !== only) continue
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

// Read from the source files, so the index is current in `slidev` dev mode and in every build.
const ID = 'virtual:slide-index'
export function slideIndex() {
  let root = ''
  return {
    name: 'slide-index',
    configResolved(c) { root = c.root },
    resolveId(id) { return id === ID ? `\0${ID}` : undefined },
    async load(id) {
      if (id !== `\0${ID}`) return
      const { entries, files } = await buildIndex(root, process.env.SINGLE_FILE)
      for (const f of files) this.addWatchFile(f)
      return `export default ${JSON.stringify(entries)}`
    },
    handleHotUpdate({ file, server }) {
      if (!file.endsWith('.md')) return
      const mod = server.moduleGraph.getModuleById(`\0${ID}`)
      if (mod) server.moduleGraph.invalidateModule(mod)
    },
  }
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const { entries } = await buildIndex(join(dirname(fileURLToPath(import.meta.url)), '..'))
  const untitled = entries.filter(e => !e.title)
  console.log(`${entries.length} slides, ${untitled.length} without a title, ${JSON.stringify(entries).length} bytes`)
  for (const e of untitled) console.log(`  untitled: ${e.deck} ${e.no}`)
}
