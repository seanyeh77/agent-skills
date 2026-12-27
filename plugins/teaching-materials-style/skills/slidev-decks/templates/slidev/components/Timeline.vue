<script setup>
import { computed } from 'vue'
import { useClicks } from '../utils/clicks.js'
import { usePhases } from '../utils/phases.js'
import Stepper from './Stepper.vue'

// Jobs that repeat (schedules, polls, backups): one row per job, one mark per run. Every click adds a row, and a clock
// passes over it once while its marks appear. Work that lasts from a start to an end: DgLanes, one row of it: Gantt.
// rows: [{ t, every, first }], t: English label; first: time of the first run (default 0). Or at: [times] instead of every.
// length: end of the axis. tick: distance of the labels on it. unit: printed at its left end.
// captions: one per row; clicks in the frontmatter = rows - 1. Up to 5 rows.
const props = defineProps({
  rows: { type: Array, required: true },
  length: { type: Number, default: 60 },
  tick: { type: Number, default: 10 },
  unit: { type: String, default: 'minute' },
  captions: { type: Array, default: () => [] },
  sample: Boolean,
})
const clk = useClicks('timeline:' + props.rows.map((r) => r.t).join('|'))
const step = computed(() => Math.min(clk.value, props.rows.length - 1))
const RUN = 1800, W = 1600, X0 = 330, X1 = W - 30, Y0 = 70, RH = 120, MARK = 26
const { busy, quick } = usePhases(step, () => [RUN])
const H = computed(() => Y0 + props.rows.length * RH)
const x = (v) => X0 + ((X1 - X0) * v) / props.length
const y = (i) => Y0 + (i + 0.5) * RH
const upTo = (first, every) => Array.from({ length: Math.floor((props.length - first) / every + 1e-9) + 1 }, (_, k) => +(first + k * every).toPrecision(12))
const runs = (r) => r.at ?? upTo(r.first ?? 0, r.every)
const wait = (i, v) => (step.value === i && !quick.value ? `${(RUN * v) / props.length}ms` : '0ms')
</script>

<template>
  <Stepper :steps="rows.length" :captions="captions" :width="W" :sample="sample">
    <svg :data-busy="busy ? '' : null" :viewBox="`-4 -4 ${W + 8} ${H + 8}`" role="img" aria-label="When each job runs">
      <text x="0" y="34" class="m">{{ unit }}</text>
      <g v-for="v in upTo(0, tick)" :key="v">
        <path class="tl-grid" :d="`M${x(v)} ${Y0 - 16}V${H}`" />
        <text class="m" :x="x(v)" y="34" text-anchor="middle">{{ v }}</text>
      </g>
      <g v-for="(r, i) in rows" :key="r.t" class="f" :class="{ off: step < i }">
        <text x="0" :y="y(i) + 9" class="b">{{ r.t }}</text>
        <path class="tl-line" :d="`M${X0} ${y(i)}H${X1}`" />
        <rect v-for="v in runs(r)" :key="v" class="tl-mark" :class="{ off: step < i, now: step === i }" :x="x(v) - MARK / 2" :y="y(i) - 30" :width="MARK" height="60" :style="{ transitionDelay: wait(i, v) }" />
      </g>
      <path :key="step" class="tl-clock" :class="{ run: !quick && busy }" :d="`M0 ${y(step) - 48}v96`" :style="{ '--a': X0 + 'px', '--b': X1 + 'px', '--run': RUN + 'ms' }" />
    </svg>
  </Stepper>
</template>

<style>
.slidev-layout .sd svg .tl-grid { stroke: var(--line); stroke-width: 1.5px; }
.slidev-layout .sd svg .tl-line { stroke: #333; stroke-width: 2px; }
.slidev-layout .sd svg .tl-mark { fill: #6eea9e; stroke: #1a1a1a; stroke-width: 2px; transition: opacity .2s, stroke .35s, stroke-width .35s; }
.slidev-layout .sd svg .tl-mark.now { stroke: var(--accent); stroke-width: 4px; }
.slidev-layout .sd svg .tl-mark.off { opacity: 0; }
.slidev-layout .sd svg .tl-clock { stroke: var(--accent); stroke-width: 5px; opacity: 0; }
.slidev-layout .sd svg .tl-clock.run { animation: tl-run var(--run) linear; }
@keyframes tl-run { 0% { transform: translateX(var(--a)); opacity: 1 } 98% { opacity: 1 } 100% { transform: translateX(var(--b)); opacity: 0 } }
@media (prefers-reduced-motion: reduce) { .slidev-layout .sd svg .tl-mark { transition: none; } }
</style>
