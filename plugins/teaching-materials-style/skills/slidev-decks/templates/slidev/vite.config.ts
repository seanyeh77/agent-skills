import { defineConfig } from 'vite'
import { slideIndex } from './scripts/slide-index.mjs'

// slideIndex() supplies virtual:slide-index to the search dialog (components/SlideSearch.vue).
// SINGLE_FILE=<deck>, set by finish_deck.py of the skill: the whole deck in one HTML file that opens without a server.
export default defineConfig(async () => {
  if (!process.env.SINGLE_FILE) return { plugins: [slideIndex()] }
  const { viteSingleFile } = await import('vite-plugin-singlefile')
  return { plugins: [slideIndex(), viteSingleFile({ removeViteModuleLoader: true })], build: { assetsInlineLimit: 1e8 } }
})
