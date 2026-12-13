import katex from 'katex'

// Text with inline LaTeX between $...$, as HTML for v-html: the math through KaTeX (the same renderer
// Slidev uses for $...$ in the markdown, whose stylesheet the deck already loads), the rest escaped.
const esc = (s) => s.replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]))

export function tex(s) {
  return s.split(/(\$[^$]+\$)/).map((part) =>
    part.length > 1 && part.startsWith('$') && part.endsWith('$')
      ? katex.renderToString(part.slice(1, -1), { throwOnError: false, output: 'html' })
      : esc(part)).join('')
}

// The same for text that is already HTML (a layout's v-html item text): only the $...$ parts change.
export function texHtml(s) {
  return String(s).split(/(\$[^$]+\$)/).map((part) =>
    part.length > 1 && part.startsWith('$') && part.endsWith('$')
      ? katex.renderToString(part.slice(1, -1), { throwOnError: false, output: 'html' })
      : part).join('')
}
