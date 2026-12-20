import { defineShortcutsSetup } from '@slidev/types'
import { searchOpen } from '../utils/search.js'

// / opens the search over every deck (components/SlideSearch.vue).
export default defineShortcutsSetup((_nav, base) => [
  ...base,
  { name: 'search', key: '/', fn: () => { searchOpen.value = true } },
])
