import { defineShortcutsSetup } from '@slidev/types'
import { searchOpen } from '../utils/search.js'

// / opens the slide search (components/SlideSearch.vue).
export default defineShortcutsSetup((_nav, base) => [
  ...base,
  { name: 'search', key: '/', fn: () => { searchOpen.value = true } },
])

// With a Chinese input method on, the / key arrives as ㄥ or Process, which Slidev does not match.
if (typeof window !== 'undefined') {
  window.addEventListener('keydown', (e) => {
    if (e.code !== 'Slash' || e.key === '/' || e.shiftKey || e.ctrlKey || e.metaKey || e.altKey || searchOpen.value) return
    if (e.target instanceof Element && e.target.closest('input, textarea, [contenteditable]')) return
    e.preventDefault()
    searchOpen.value = true
  })
}
