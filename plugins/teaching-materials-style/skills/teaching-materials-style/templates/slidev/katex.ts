import { defineKatexSetup } from '@slidev/types'

// HTML only, no hidden MathML copy: the MathML duplicate is clipped on purpose, and the slide
// checker reports every clipped node as overflowing text.
export default defineKatexSetup(() => ({ output: 'html' }))
