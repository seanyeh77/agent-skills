<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useClicks } from '../utils/clicks.js'

// A real screenshot seen through a window that zooms and moves, one view per click (references/wiring.md).
// views: [{ src, alt, r, hl }], one per step, the opening included; clicks in the frontmatter = views - 1.
//   src: file in public/, all of one size. r: [x, y, w, h] that fills the window; without it, the whole picture.
//   hl: [x, y, w, h] of the accent frame; default r, false for none.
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
const url = (u) => (u.startsWith('data:') ? u : import.meta.env.BASE_URL + u)
</script>

<template>
  <div ref="el" class="cam" :class="{ still }" :style="{ height: h + 'px' }">
    <div class="cam-page" :style="{ width: page[0] + 'px', height: page[1] + 'px', transform: `translate(${cam.x}px, ${cam.y}px) scale(${cam.s})` }">
      <img v-for="u in srcs" :key="u" :src="url(u)" :alt="u === view.src ? view.alt : ''" :class="{ on: u === view.src }" :aria-hidden="u !== view.src">
      <div class="cam-hl" :class="{ on: lit }" :style="{ left: last[0] + 'px', top: last[1] + 'px', width: last[2] + 'px', height: last[3] + 'px', borderWidth: 5 / cam.s + 'px' }" />
    </div>
  </div>
</template>

<style>
.cam { position: relative; width: 100%; overflow: hidden; }
.cam-page { position: absolute; left: 0; top: 0; transform-origin: 0 0; transition: transform .9s ease-in-out; outline: 1.5px solid var(--line); }
.cam-page img { position: absolute; inset: 0; width: 100%; height: 100%; max-width: none; opacity: 0; transition: opacity .35s; }
.cam-page img.on { opacity: 1; }
.cam-hl { position: absolute; box-sizing: border-box; border: 2px solid var(--accent); opacity: 0; transition: opacity .35s, left .9s ease-in-out, top .9s ease-in-out, width .9s ease-in-out, height .9s ease-in-out, border-width .9s ease-in-out; }
.cam-hl.on { opacity: 1; }
.cam.still .cam-page, .cam.still .cam-hl { transition: none; }
@media (prefers-reduced-motion: reduce) { .cam-page, .cam-hl { transition: none; } }
</style>
