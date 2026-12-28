// One copy button for everything the audience may want to paste: code blocks (Slidev's own button), JsonDoc, which is
// a code block too, and every finished command of TerminalTyping. A new component needs only
//   <button type="button" tabindex="-1" class="slidev-code-copy" data-copy="the text" aria-label="Copy" />
// The look (icon, place, shown while the pointer is over the block) is in styles/motion.css. Imported once by
// setup/main.ts; the components import it too, for a deck whose main.ts is older.
const find = (e) => e.target instanceof Element ? e.target.closest('.slidev-code-copy') : null

// Shiki Magic Move draws its line ends as <br>, and keeps the old words for the moment that they fade out.
function codeText(code) {
  const c = code.cloneNode(true)
  c.querySelectorAll('[class*="-leave-"]').forEach((x) => x.remove())
  c.querySelectorAll('br').forEach((x) => x.replaceWith('\n'))
  return c.textContent.replace(/\n$/, '')
}

async function write(text) {
  try { await navigator.clipboard.writeText(text) } catch { // no clipboard API: http from another computer
    const t = document.createElement('textarea')
    t.value = text
    document.body.appendChild(t)
    t.select()
    document.execCommand('copy')
    t.remove()
  }
}

if (typeof document !== 'undefined' && !window.__copyButtons) {
  window.__copyButtons = true
  // Slidev turns its arrow keys off while a button has the focus: never give it.
  document.addEventListener('mousedown', (e) => { if (find(e)) e.preventDefault() }, true)
  document.addEventListener('click', async (e) => {
    const b = find(e)
    if (!b) return
    e.stopPropagation()
    await write(b.dataset.copy ?? codeText(b.parentElement.querySelector('.slidev-code')))
    document.activeElement?.blur?.()
    b.classList.add('done')
    setTimeout(() => b.classList.remove('done'), 1200)
  }, true)
  // No button in the presenter view, which has the same slides, nor in print.
  document.addEventListener('mouseover', () => {
    const at = location.pathname + location.search + location.hash
    document.documentElement.classList.toggle('no-copy', /\/(presenter|print|export)\b|[?&]print\b/.test(at))
  }, true)
}
