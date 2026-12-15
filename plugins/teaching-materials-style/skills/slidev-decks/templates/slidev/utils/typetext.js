// Text that changes one character at a time, like Motion Canvas's text tween (txt.text(next, seconds)).
// Interface (used by every component whose text changes with the clicks):
//   lerpText(from, to, t)  the text at progress t (0..1): its length moves from from.length to to.length,
//                          and position i already shows to[i] once t passes i / length, else from[i].
//   typeMs(from, to)       duration in ms: 200 ms plus 4 ms per character, at most 330 ms.
//   useTypedText(source)   a ref that follows source (a ref or getter of a string): on a change it plays the
//                          tween with requestAnimationFrame; the first value and prefers-reduced-motion jump at once.
// Ends: lerpText(a, b, 0) === a and lerpText(a, b, 1) === b; in between, every character comes from a or b.
import { onBeforeUnmount, ref, watch } from 'vue'

export function lerpText(from, to, t) {
  if (t <= 0) return from
  if (t >= 1) return to
  const n = Math.round(from.length + (to.length - from.length) * t)
  let out = ''
  for (let i = 0; i < n; i++) out += (n && i / n < t ? to[i] ?? from[i] : from[i] ?? to[i]) ?? ''
  return out
}

export const typeMs = (from, to) => Math.min(330, 200 + 4 * Math.max(from.length, to.length))

const reduced = () => typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches

export function useTypedText(source) {
  const get = typeof source === 'function' ? source : () => source.value
  const shown = ref(String(get() ?? ''))
  let raf = 0
  watch(get, (next) => {
    next = String(next ?? '')
    cancelAnimationFrame(raf)
    const from = shown.value
    if (from === next || reduced()) { shown.value = next; return }
    const ms = typeMs(from, next)
    const t0 = performance.now()
    const tick = (now) => {
      const t = Math.min(1, (now - t0) / ms)
      shown.value = lerpText(from, next, t)
      if (t < 1) raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
  })
  onBeforeUnmount(() => cancelAnimationFrame(raf))
  return shown
}
