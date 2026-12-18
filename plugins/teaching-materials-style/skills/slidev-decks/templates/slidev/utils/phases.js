import { onBeforeUnmount, ref, watch } from 'vue'
import { onSlideLeave } from '@slidev/client'

// Timed phases inside one click, for a slide that plays a process.
//
// usePhases(step, times) -> { phase, busy, quick }
//   step   ref with the step number (from useClicks)
//   times  function (step) => [ms, ...]: the wait before each phase of that step; [] plays nothing
//   phase  0 when the step starts, then 1, 2, ...; times(step).length is the end state
//   busy   true while phases are still to come; bind it to data-busy on the root of the component
//   quick  true when the current state was jumped to: leave out scanning and movement
//   at     at(k, n): is this step k, from phase n on? For the parts of step k.
//   since  since(k, n): at(k, n), or any later step. For parts that stay once shown.
//
// Ask with at or since, not with phase alone: phase answers for the current step only. A part of another
// step that tests `phase < n` stays on while an ancestor hides it, and at the next click the two opacities
// cross: the part shows for a moment as the ancestor fades in. A part hidden by an ancestor is itself off.
//
// Only one step forward plays. Going back, loading a step directly and prefers-reduced-motion show
// the end state at once. The next click during play drops the rest and plays the next step. Leaving
// the slide ends the play too: Slidev only hides the slide, so the component is not unmounted.
//
// The phases of a click start within LIMIT, longer lists are sped up. With the last fade (0.35 s)
// a click plays 3.5 s at most.
const LIMIT = 3150

export function usePhases(step, times) {
  const phase = ref(0)
  const busy = ref(false)
  const quick = ref(false)
  let timer

  function settle() {
    clearTimeout(timer)
    busy.value = false
    phase.value = times(step.value).length
  }
  function play() {
    clearTimeout(timer)
    const waits = times(step.value)
    const speed = Math.min(1, LIMIT / waits.reduce((a, b) => a + b, 0))
    const start = performance.now()
    let due = 0
    phase.value = 0
    const next = () => {
      busy.value = phase.value < waits.length
      if (!busy.value) return
      due += waits[phase.value] * speed
      timer = setTimeout(() => { phase.value++; next() }, start + due - performance.now())
    }
    next()
  }

  settle()
  watch(step, (now, old) => {
    quick.value = now !== old + 1 || matchMedia('(prefers-reduced-motion: reduce)').matches
    if (quick.value) settle()
    else play()
  })
  onSlideLeave(settle)
  onBeforeUnmount(settle)
  const at = (k, n = 0) => step.value === k && phase.value >= n
  const since = (k, n = 0) => step.value > k || at(k, n)
  return { phase, busy, quick, at, since }
}
