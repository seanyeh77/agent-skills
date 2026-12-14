import { onBeforeUnmount, onMounted, onUpdated, ref, watch } from 'vue'
import { useSlideContext } from '@slidev/client'

// Click count for components that animate with CSS transitions.
//
// After a page change with `transition: view-transition`, Slidev renders the slideshow in a
// plain div; the first click on the new slide flips it back to a TransitionGroup, which
// re-creates every slide. The new component is set up with the old click count and receives
// the new one in the same frame, before the browser has drawn the old state, so a CSS
// transition has nothing to start from and the elements jump.
//
// useClicks(key) returns the click count as a ref that only follows the slide's count once
// the component has been drawn (two animation frames after mount). A change that arrives
// earlier is applied then, so the transition plays. As a second guard, a component re-created
// within REMOUNT_MS of its previous instance starts from the count that instance last showed.
// Entering a slide from either side, or a reload, shows the current count at once.
const REMOUNT_MS = 500
const lastShown = new Map() // key -> { clicks, t }

export function useClicks(key) {
  const { $clicks } = useSlideContext()
  const prev = lastShown.get(key)
  const resumed = !!prev && performance.now() - prev.t < REMOUNT_MS
  const shown = ref(resumed ? prev.clicks : $clicks.value)
  let drawn = false

  watch($clicks, (v) => { if (drawn) shown.value = v })
  onMounted(() => {
    requestAnimationFrame(() => requestAnimationFrame(() => {
      drawn = true
      shown.value = $clicks.value
    }))
  })
  const remember = () => lastShown.set(key, { clicks: shown.value, t: performance.now() })
  onMounted(remember)
  onUpdated(remember)
  onBeforeUnmount(remember)
  return shown
}
