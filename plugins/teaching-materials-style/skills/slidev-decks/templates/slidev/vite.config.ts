import { defineConfig } from 'vite'
import { slideIndex } from './scripts/slide-index.mjs'

// slideIndex() supplies virtual:slide-index to the search dialog (components/SlideSearch.vue).
export default defineConfig({ plugins: [slideIndex()] })
