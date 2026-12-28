<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useClicks } from '../utils/clicks.js'

// A real screenshot seen through a window that zooms and moves, one view per click (references/wiring.md).
// views: [{ src, alt, r, hl }], one per step, the opening included; clicks in the frontmatter = views - 1.
//   src: file in public/, all of one size. r: [x, y, w, h] that fills the window; without it, the whole picture.
//   hl: [x, y, w, h] of the accent frame; default r, false for none.
//   drag: a control of the product that the presenter can drag, such as a time slider:
//     { frames: { 0: 'a.webp', 1: ... }, x: [x of 0, x of the largest], area: [x, y, w, h], y, to, via }
//     frames: a real picture of each place of the control (not every place needs one: the nearest is shown), the size of src.
//     area: where it can be grabbed. y: height of the square that marks the grip. to: the place that src shows.
//     via: on the way in, the grip moves to this place and back once, as a demonstration.
// page: width and height of the screenshot in CSS pixels, the unit of r and hl (a 2x picture has twice as many pixels).
// h: height of the window. max: largest zoom, so that a small part does not get blurred.
const props = defineProps({
  views: { type: Array, required: true },
  page: { type: Array, default: () => [1280, 950] },
  h: { type: Number, default: 780 },
  max: { type: Number, default: 3.2 },
})
const clk = useClicks('cam:' + props.views.map((v) => v.src.slice(-60) + (v.r ?? '') + (v.hl ?? '')).join('|'))
const cur = computed(() => Math.min(clk.value, props.views.length - 1))
const view = computed(() => props.views[cur.value])
const srcs = [...new Set(props.views.map((v) => v.src))]
const el = ref(null), W = ref(1400), H = ref(props.h)
// The slide is mounted while hidden, with size 0, and the layout may give the window less height than h:
// measure when it is shown, without playing a move for it.
const still = ref(true)
let ro = null
onMounted(() => {
  ro = new ResizeObserver(() => {
    if (!el.value?.clientWidth) return
    still.value = true
    W.value = el.value.clientWidth
    H.value = el.value.clientHeight
    requestAnimationFrame(() => requestAnimationFrame(() => { still.value = false }))
  })
  ro.observe(el.value)
})
onUnmounted(() => ro?.disconnect())
const PAD = 26
const cam = computed(() => {
  const [pw, ph] = props.page, r = view.value.r
  const [x, y, w, h] = r ?? [0, 0, pw, ph], pad = r ? PAD : 0
  const s = Math.min((W.value - 2 * pad) / w, (H.value - 2 * pad) / h, props.max)
  // centred on r, but never past the edge of the picture when the picture is larger than the window
  const fit = (at, len, all, win) => (all * s <= win ? (win - all * s) / 2 : Math.min(0, Math.max(win - all * s, win / 2 - (at + len / 2) * s)))
  return { s, x: fit(x, w, pw, W.value), y: fit(y, h, ph, H.value) }
})
const frame = (v) => (v.hl === false ? null : v.hl || v.r)
const lit = computed(() => !!frame(view.value))
// a step without a frame fades it out where it was
const last = computed(() => {
  for (let i = cur.value; i >= 0; i--) if (frame(props.views[i])) return frame(props.views[i])
  return [0, 0, ...props.page]
})

// The control that can be dragged. `at` is its place. The pictures of the step before and the step after are in the page
// too: loaded when the control is grabbed, and there to fade out.
const drag = computed(() => view.value.drag)
const sets = computed(() => props.views.map((v, i) => ({ i, d: v.drag })).filter(({ i, d }) => d && Math.abs(i - cur.value) <= 1))
const at = ref(0), held = ref(false), playing = ref(false)
let raf = 0
const places = (d) => Object.keys(d.frames).map(Number)
const most = (d) => Math.max(...places(d), d.to)
const shown = computed(() => {
  if (!drag.value || at.value === drag.value.to) return null
  const near = [...places(drag.value), drag.value.to].reduce((a, b) => (Math.abs(b - at.value) < Math.abs(a - at.value) ? b : a))
  return near === drag.value.to ? null : near
})
const gripX = (d) => { const [a, b] = d.x; return a + (((d === drag.value ? shown.value : null) ?? d.to) / most(d)) * (b - a) }
const stop = () => { cancelAnimationFrame(raf); playing.value = false }
watch(cur, (now, old) => {
  stop()
  held.value = false
  const d = drag.value
  if (!d) return
  at.value = d.to
  if (d.via === undefined || now !== old + 1 || matchMedia('(prefers-reduced-motion: reduce)').matches) return
  playing.value = true
  const t0 = performance.now(), WAIT = 1300, GO = 2100 // the window has stopped and the grip is visible; there and back
  const tick = (t) => {
    const p = Math.min(1, Math.max(0, (t - t0 - WAIT) / GO))
    at.value = Math.round(d.to + (d.via - d.to) * (1 - Math.cos(2 * Math.PI * p)) / 2)
    if (p < 1) raf = requestAnimationFrame(tick)
    else playing.value = false
  }
  raf = requestAnimationFrame(tick)
}, { flush: 'sync' })
onMounted(() => { if (drag.value) at.value = drag.value.to })
onUnmounted(stop)
function pull(ev) {
  const r = ev.currentTarget.getBoundingClientRect(), [x, , w] = drag.value.area, [a, b] = drag.value.x
  const px = x + ((ev.clientX - r.left) / r.width) * w
  at.value = Math.round(Math.min(1, Math.max(0, (px - a) / (b - a))) * most(drag.value))
}
function grab(ev) {
  if (ev.button) return
  stop()
  held.value = true
  ev.currentTarget.setPointerCapture(ev.pointerId)
  pull(ev)
}
const url = (u) => (u.startsWith('data:') ? u : import.meta.env.BASE_URL + u)
</script>

<template>
  <div ref="el" class="cam" :class="{ still }" :data-busy="playing ? '' : null" :style="{ height: h + 'px' }">
    <div class="cam-page" :style="{ width: page[0] + 'px', height: page[1] + 'px', transform: `translate(${cam.x}px, ${cam.y}px) scale(${cam.s})` }">
      <img v-for="u in srcs" :key="u" :src="url(u)" :alt="u === view.src ? view.alt : ''" :class="{ on: u === view.src }" :aria-hidden="u !== view.src">
      <template v-for="{ i, d } in sets" :key="'d' + i">
        <img v-for="k in places(d)" :key="k" :src="url(d.frames[k])" alt="" decoding="sync" class="cam-place" :class="{ now: d === drag, on: d === drag && k === shown }" aria-hidden="true">
      </template>
      <div class="cam-hl" :class="{ on: lit }" :style="{ left: last[0] + 'px', top: last[1] + 'px', width: last[2] + 'px', height: last[3] + 'px', borderWidth: 5 / cam.s + 'px' }" />
      <div v-for="{ i, d } in sets" :key="'g' + i" class="cam-grip" :class="{ on: d === drag, held }" :style="{ left: gripX(d) + 'px', top: d.y + 'px' }" />
      <template v-if="drag">
        <!-- Slidev must not take a drag or a tap here for a change of slide -->
        <div
          class="cam-drag" :style="{ left: drag.area[0] + 'px', top: drag.area[1] + 'px', width: drag.area[2] + 'px', height: drag.area[3] + 'px' }"
          @pointerdown.stop="grab" @pointermove.stop="held && $event.buttons && pull($event)" @pointerup.stop="held = false" @pointercancel.stop="held = false" @lostpointercapture="held = false"
          @click.stop @touchstart.stop @touchmove.stop @touchend.stop
        />
      </template>
    </div>
  </div>
</template>

<style>
.cam { position: relative; width: 100%; overflow: hidden; }
.cam-page { position: absolute; left: 0; top: 0; transform-origin: 0 0; transition: transform .9s ease-in-out; outline: 1.5px solid var(--line); }
.cam-page img { position: absolute; inset: 0; width: 100%; height: 100%; max-width: none; opacity: 0; transition: opacity .35s; }
.cam-page img.on { opacity: 1; }
.cam-page img.cam-place.now { transition: none; }
.cam-drag { position: absolute; cursor: ew-resize; touch-action: none; user-select: none; }
.cam-grip { position: absolute; box-sizing: border-box; width: 34px; height: 34px; margin: -17px 0 0 -17px; border: 4px solid var(--accent); pointer-events: none; opacity: 0; transition: opacity .35s, background-color .15s; }
.cam-grip.on { opacity: 1; transition-delay: .9s, 0s; } /* once the window has stopped */
.cam-grip.held { background: color-mix(in srgb, var(--accent) 25%, transparent); }
.cam-hl { position: absolute; box-sizing: border-box; border: 2px solid var(--accent); opacity: 0; transition: opacity .35s, left .9s ease-in-out, top .9s ease-in-out, width .9s ease-in-out, height .9s ease-in-out, border-width .9s ease-in-out; }
.cam-hl.on { opacity: 1; }
.cam.still .cam-page, .cam.still .cam-hl { transition: none; }
@media (prefers-reduced-motion: reduce) { .cam-page, .cam-hl, .cam-grip { transition: none; } }
</style>
