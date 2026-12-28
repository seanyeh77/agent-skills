import { ref } from 'vue'

// Opens the search dialog (components/SlideSearch.vue): set by the / shortcut (setup/shortcuts.ts) and the page number (slide-top.vue).
export const searchOpen = ref(false)

const SNIPPET = 36

// The folder name of the open deck, or undefined. Two decks may have the same title: then the folder in
// the address decides, and in dev mode, where the address has no folder, the number of slides.
export function currentDeck(entries, { title, total, pathname }) {
  const decks = [...new Set(entries.map(e => e.deck))]
  if (decks.length < 2) return decks[0]
  const titled = decks.filter(d => entries.find(e => e.deck === d).deckTitle === title)
  if (titled.length === 1) return titled[0]
  const among = titled.length ? titled : decks
  const folder = pathname.replace(/\/(index\.html)?$/, '').split('/').pop()
  return among.find(d => d === folder) ?? among.find(d => entries.filter(e => e.deck === d).length === total)
}

// Entries of virtual:slide-index matching every word of the query (case ignored), best first:
// words in the title rank above words in the chapter, which rank above words only in the text.
// Ties keep the deck order and page order of the index. Each result gets `snippet`, a piece of
// the text around the first word, when the title does not contain every word.
export function searchSlides(entries, query, limit = 40) {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean)
  if (!words.length) return { results: [], total: 0 }
  const hits = []
  entries.forEach((e, order) => {
    const title = e.title.toLowerCase()
    const chapter = e.chapter.toLowerCase()
    const body = e.body.toLowerCase()
    let score = 0
    for (const w of words) {
      if (title === w) score += 100
      else if (title.startsWith(w)) score += 60
      else if (title.includes(w)) score += 40
      else if (chapter.includes(w)) score += 15
      else if (body.includes(w)) score += 5
      else return
    }
    hits.push({ e, score, order, inTitle: words.every(w => title.includes(w)) })
  })
  hits.sort((a, b) => b.score - a.score || a.order - b.order)
  const results = hits.slice(0, limit).map(({ e, inTitle }) => ({
    ...e,
    snippet: inTitle ? '' : snippet(e.body, words.find(w => !e.title.toLowerCase().includes(w))),
  }))
  return { results, total: hits.length }
}

function snippet(body, word) {
  const at = body.toLowerCase().indexOf(word)
  if (at < 0) return ''
  const start = Math.max(0, at - SNIPPET)
  const end = Math.min(body.length, at + word.length + SNIPPET)
  return (start > 0 ? '…' : '') + body.slice(start, end) + (end < body.length ? '…' : '')
}

// The query words in `text` as [text, isMatch] pieces, to show matches in bold.
export function marks(text, query) {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean)
  if (!words.length || !text) return [[text, false]]
  const escaped = words.map(w => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))
  return text.split(new RegExp(`(${escaped.join('|')})`, 'i')).filter(Boolean)
    .map(p => [p, words.includes(p.toLowerCase())])
}
