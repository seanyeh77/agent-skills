<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useClicks } from '../utils/clicks.js'
import { usePhases } from '../utils/phases.js'
import { typeMs } from '../utils/typetext.js'
import Stepper from './Stepper.vue'
import TypeText from './TypeText.vue'

// Data-driven step diagram in the Miro palette. Coordinates are SVG user units (1:1 px).
// boxes:  { x, y, w, h, c: node|svc|outer|bar|plain, t: 'line1\nline2', from, hl: [steps], m, b, size, at: 'top' }
// lines:  { p: [[x,y],...], from, hl: [steps], arrow: 'end'|'both'|'none', dash }
// labels: { x, y, t, from, a: start|middle|end, m, b, mut, hl: [steps], size }
// from: first step the element appears (default 1), until: the last one. hl: steps where it is drawn in the accent.
// Order inside one click, all optional (without it everything of a click appears together):
//   draw       lines are drawn from their first point to the last, then the arrowhead appears (one-way arrows only)
//   seq        place of an element in the step where it appears: 0 at once, 1 next, 2 after that, ...
//   out        the same for the step in which it disappears (until + 1)
//   marks      { at: { step: id, step: { place: id, ... } }, until, out, t }: accent frame around the box
//              with that id; it moves from box to box. t: short name in its corner
// The default slot is drawn under the lines, for shapes that are not boxes.
const props = defineProps({
  w: { type: Number, required: true },
  h: { type: Number, required: true },
  steps: { type: Number, default: 1 },
  captions: { type: Array, default: () => [] },
  boxes: { type: Array, default: () => [] },
  lines: { type: Array, default: () => [] },
  labels: { type: Array, default: () => [] },
  label: { type: String, default: 'Diagram' },
  marks: { type: Array, default: () => [] },
  draw: Boolean,
  gloss: { type: String, default: '' },
})
const clk = useClicks('dg:' + props.label)
const s = computed(() => Math.min(clk.value, props.steps - 1) + 1)

// Duration in ms of what can happen in one place of the order; GAP lies between two places.
const FADE = 350, MOVE = 500, GAP = 40
const len = (p) => p.slice(1).reduce((sum, q, i) => sum + Math.hypot(q[0] - p[i][0], q[1] - p[i][1]), 0)
const drawMs = (l) => Math.round(Math.min(700, Math.max(250, len(l.p))))
// Where a mark is: [{ step, seq, box }] in order. It appears with the first one.
const route = (m) => Object.entries(m.at).flatMap(([step, to]) =>
  Object.entries(typeof to === 'object' ? to : { 0: to }).map(([seq, id]) => ({ step: +step, seq: +seq, box: props.boxes.find((b) => b.id === id) })))
const marks = computed(() => props.marks.map((m) => ({ ...m, route: route(m), from: route(m)[0].step, seq: route(m)[0].seq })))
const events = computed(() => [
  ...[...props.boxes, ...props.labels, ...marks.value].map((e) => ({ step: e.from ?? 1, seq: e.seq ?? 0, ms: FADE })),
  ...props.lines.map((l) => ({ step: l.from ?? 1, seq: l.seq ?? 0, ms: props.draw ? drawMs(l) : FADE })),
  ...[...props.boxes, ...props.labels, ...props.lines, ...marks.value].filter((e) => e.until).map((e) => ({ step: e.until + 1, seq: e.out ?? 0, ms: FADE })),
  ...marks.value.flatMap((m) => m.route.slice(1).map((r) => ({ ...r, ms: MOVE }))),
])
const { phase, busy, quick } = usePhases(s, (step) => {
  const now = events.value.filter((e) => e.step === step)
  return Array.from({ length: Math.max(0, ...now.map((e) => e.seq)) }, (_, k) => Math.max(0, ...now.filter((e) => e.seq === k).map((e) => e.ms)) + GAP)
})
const reached = (step, seq = 0) => s.value > step || (s.value === step && phase.value >= seq)
const on = (e) => reached(e.from ?? 1, e.seq) && (e.until === undefined || !reached(e.until + 1, e.out))
const boxOf = (m) => (m.route.filter((r) => reached(r.step, r.seq)).pop() ?? m.route[0]).box
// Arrowhead of a drawn line: the same triangle as the marker, at the last point.
const head = (p) => {
  const [a, b] = p.slice(-2)
  return `translate(${b[0]} ${b[1]}) rotate(${(Math.atan2(b[1] - a[1], b[0] - a[0]) * 180) / Math.PI}) scale(1.6) translate(-9 -5)`
}
const hot = (e) => (e.hl ?? []).includes(s.value)
// t may be a string or { step: text } picking the latest step not after the current one
const pickAt = (t, step) => {
  if (t && typeof t === 'object') {
    const k = Object.keys(t).map(Number).filter((n) => n <= step).sort((a, b) => b - a)[0]
    return t[k ?? Math.min(...Object.keys(t).map(Number))]
  }
  return t
}
const pick = (t) => pickAt(t, s.value)
const size = (e) => e.size ?? 24
const textY = (b, i, n) => {
  const lh = size(b) * 1.3
  if (b.at === 'top') return b.y + 14 + size(b) * 0.85 + i * lh
  return b.y + b.h / 2 - ((n - 1) * lh) / 2 + i * lh + size(b) * 0.35
}
// The text lines of an element at a step, each with its y.
const linesAt = (e, step) => {
  const t = String(pickAt(e.t, step) ?? '')
  if (e.h === undefined) return [{ r: t, y: e.y }] // a label
  return t.split('\n').map((r, i, rs) => ({ r, y: textY(e, i, rs.length) }))
}
// One step forward types the changed text one character at a time (TypeText). Going back, a jump and
// prefers-reduced-motion show the text at once: `jumps` is part of the key, so the slot is created again.
// `was` is the step the current change came from; `wait` holds lines that are new at their y while the lines
// emptied at another y of the same element type out, so the two never overlap mid-change.
const jumps = ref(0), was = ref(s.value), wait = ref(false)
// The step whose replaced texts light up their boxes. Cleared after the flash (.4s): an animation that is still set
// would play again when Slidev shows the slide again.
const lit = ref(0)
let waitTimer, litTimer
watch(s, (now, old) => {
  clearTimeout(waitTimer)
  clearTimeout(litTimer)
  was.value = old
  wait.value = false
  lit.value = 0
  if (now !== old + 1 || matchMedia('(prefers-reduced-motion: reduce)').matches) { jumps.value++; return }
  lit.value = now
  litTimer = setTimeout(() => { lit.value = 0 }, 450)
  const out = [...props.boxes, ...props.labels].map((e) => emptied(e, old, now)).flat()
  if (!out.length) return
  wait.value = true
  waitTimer = setTimeout(() => { wait.value = false }, Math.max(...out.map((r) => typeMs(r, ''))))
})
onBeforeUnmount(() => { clearTimeout(waitTimer); clearTimeout(litTimer) })
const textAt = (e, step) => new Map(linesAt(e, step).map((l) => [l.y, l.r]))
// The lines of e that have text at step a and none at step b.
const emptied = (e, a, b) => {
  const after = textAt(e, b)
  return [...textAt(e, a)].filter(([y, r]) => r && !after.get(y)).map(([, r]) => r)
}
// The box had a text and gets another one. Two names in turn: the next click starts the flash again at once.
const flash = (b) => {
  const a = pickAt(b.t, was.value), z = pick(b.t)
  return lit.value === s.value && a && z && a !== z && (b.from ?? 1) < s.value && pick(b.c) !== 'outer' ? 'dg-flash' + (s.value % 2) : ''
}
// One slot per y the element uses at any step: a line keeps its place and only its characters change;
// where the number of lines changes, a slot types from or to ''.
const texts = (e) => {
  const ys = new Set()
  for (let k = 1; k <= props.steps; k++) for (const l of linesAt(e, k)) ys.add(l.y)
  const now = textAt(e, s.value)
  const before = textAt(e, was.value)
  const held = wait.value && emptied(e, was.value, s.value).length > 0
  return [...ys].map((y) => {
    const r = now.get(y) ?? ''
    const late = held && r && !before.get(y)
    return { y, r: late ? '' : r, key: y + ':' + jumps.value }
  })
}
const path = (p) => p.map((q, i) => (i ? 'L' : 'M') + q[0] + ' ' + q[1]).join(' ')
const uid = Math.random().toString(36).slice(2, 8)
</script>

<template>
  <Stepper :steps="steps" :captions="captions" :width="w" :gloss="gloss" :data-busy="busy ? '' : null">
    <svg class="dg" :class="{ 'dg-quick': quick }" :viewBox="`-6 -6 ${w + 12} ${h + 12}`" :style="{ width: w + 'px' }" role="img" :aria-label="label">
      <defs>
        <marker :id="'a' + uid" viewBox="0 0 10 10" refX="9" refY="5" markerUnits="userSpaceOnUse" markerWidth="16" markerHeight="16" orient="auto-start-reverse">
          <path d="M0 0L10 5L0 10z" class="ah" />
        </marker>
        <template v-if="draw">
          <mask v-for="(l, i) in lines" :id="'m' + i + uid" :key="'m' + i" maskUnits="userSpaceOnUse" x="-6" y="-6" :width="w + 12" :height="h + 12">
            <path :d="path(l.p)" pathLength="1" class="dg-pen" :class="{ up: !on(l) }" :style="{ '--ms': drawMs(l) + 'ms' }" />
          </mask>
        </template>
      </defs>
      <g v-for="(b, i) in boxes" :key="'b' + i" class="f" :class="{ off: !on(b) }">
        <rect :x="b.x" :y="b.y" :width="b.w" :height="b.h" :class="[pick(b.c) ?? 'node', { hl: hot(b) }, flash(b)]" />
        <text
          v-for="l in texts(b)"
          :key="l.key"
          :x="b.at === 'top' ? b.x + 16 : b.x + b.w / 2"
          :y="l.y"
          :text-anchor="b.at === 'top' ? 'start' : 'middle'"
          :class="{ m: b.m, b: b.b }"
          :style="{ fontSize: size(b) + 'px' }"
        ><TypeText :text="l.r" /></text>
      </g>
      <slot :s="s" :phase="phase" />
      <g v-for="(l, i) in draw ? lines : []" :key="'d' + i" class="f dg-line" :class="{ off: !on(l) }">
        <path :d="path(l.p)" class="ln" :class="{ hl: hot(l) }" :stroke-dasharray="l.dash ? '10 8' : null" :mask="`url(#m${i}${uid})`" />
        <path v-if="l.arrow !== 'none'" d="M0 0L10 5L0 10z" :transform="head(l.p)" class="dg-head" :class="{ off: !on(l), hl: hot(l) }" :style="{ '--ms': drawMs(l) + 'ms' }" />
      </g>
      <path
        v-for="(l, i) in draw ? [] : lines"
        :key="'l' + i"
        :d="path(l.p)"
        class="ln f"
        :class="{ off: !on(l), hl: hot(l) }"
        :stroke-dasharray="l.dash ? '10 8' : null"
        :marker-end="l.arrow === 'none' ? null : `url(#a${uid})`"
        :marker-start="l.arrow === 'both' ? `url(#a${uid})` : null"
      />
      <g v-for="(m, i) in marks" :key="'k' + i" class="f dg-mark" :class="{ off: !on(m) }" :style="{ transform: `translate(${boxOf(m).x}px, ${boxOf(m).y}px)` }">
        <rect :style="{ width: boxOf(m).w + 'px', height: boxOf(m).h + 'px' }" />
        <text v-if="m.t" x="10" y="26">{{ m.t }}</text>
      </g>
      <g v-for="(t, i) in labels" :key="'t' + i" class="f" :class="{ off: !on(t) }">
        <text
          v-for="l in texts(t)"
          :key="l.key"
          :x="t.x"
          :y="l.y"
          :text-anchor="t.a ?? 'middle'"
          :class="{ m: t.m, b: t.b, mut: t.mut, acc: hot(t) }"
          :style="{ fontSize: size(t) + 'px' }"
        ><TypeText :text="l.r" /></text>
      </g>
    </svg>
  </Stepper>
</template>

<style>
.sd svg text { white-space: pre; }
.sd svg text.mut { fill: var(--ink-muted); }
.sd svg text.acc { fill: var(--accent-text); font-weight: 600; }
.sd svg rect.hl { stroke: var(--accent); stroke-width: 5px; }
.sd svg path.ln.hl { stroke: var(--accent); stroke-width: 4px; }
.sd svg .dg-flash0 { animation: dg-flash0 .4s; }
.sd svg .dg-flash1 { animation: dg-flash1 .4s; }
@keyframes dg-flash0 { 42% { fill: #94f2b8; } }
@keyframes dg-flash1 { 42% { fill: #94f2b8; } }
.sd svg .dg-pen { fill: none; stroke: #fff; stroke-width: 12px; stroke-dasharray: 1 1; }
.sd svg .dg-pen.up { stroke-dashoffset: 1; }
.sd svg .dg-head { fill: #333; stroke: none; }
.sd svg .dg-head.hl { fill: var(--accent); }
.sd svg .dg-mark rect { fill: none; stroke: var(--accent); stroke-width: 5px; }
.sd svg .dg-mark text { fill: var(--accent-text); font-size: 24px; font-weight: 600; }
</style>
