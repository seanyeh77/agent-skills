<script setup>
import { computed } from 'vue'
import { useClicks } from '../utils/clicks.js'
import Stepper from './Stepper.vue'

// Several rows on one time axis: threads on a core, pipeline stages, requests. One row only: Gantt.
// rows: [{ label, segs: [[text, start, end, kind]] }],
// kind: run (green), stall (white), flush (gray), idle (white, no text).
// show[i]: rows visible at step i; captions[i]: caption of step i; unit: printed at the left end of the axis.
// Up to 6 rows. The end of the longest row is the end of the axis.
const props = defineProps({
  rows: { type: Array, required: true },
  show: { type: Array, required: true },
  captions: { type: Array, default: () => [] },
  unit: { type: String, default: 'cycle' },
})
const clk = useClicks('lanes:' + props.captions.join('|'))
const s = computed(() => Math.min(clk.value, props.show.length - 1))
const LW = 220, X0 = LW + 20, W = 1320, RH = 84, GAP = 28, AX = 56
const T = computed(() => Math.max(...props.rows.flatMap((r) => r.segs.map((g) => g[2]))))
const x = (t) => X0 + (t / T.value) * W
const y = (i) => i * (RH + GAP)
const H = computed(() => y(props.rows.length - 1) + RH + AX)
// Round distances (1, 2 or 5 times a power of ten), at most 15 ticks.
const ticks = computed(() => {
  const e = 10 ** Math.floor(Math.log10(T.value / 14)), d = [1, 2, 5, 10].map((k) => k * e).find((k) => T.value / k <= 14)
  return Array.from({ length: Math.floor(T.value / d + 1e-9) + 1 }, (_, i) => +(i * d).toPrecision(12))
})
const fill = { run: '#6eea9e', stall: '#ffffff', flush: '#aeacac', idle: '#ffffff' }
</script>

<template>
  <Stepper :steps="show.length" :captions="captions" :width="X0 + W + 8">
    <svg :viewBox="`-4 -4 ${X0 + W + 8} ${H + 8}`" role="img" aria-label="Timeline lanes">
      <g v-for="(r, i) in rows" :key="i" class="f" :class="{ off: i >= show[s] }">
        <text :x="LW" :y="y(i) + RH / 2 + 9" text-anchor="end" class="b">{{ r.label }}</text>
        <rect :x="X0" :y="y(i)" :width="W" :height="RH" class="plain" />
        <g v-for="(g, k) in r.segs" :key="k">
          <rect :x="x(g[1])" :y="y(i)" :width="x(g[2]) - x(g[1])" :height="RH" :style="{ fill: fill[g[3]] }" stroke="#1a1a1a" stroke-width="2" />
          <text :x="(x(g[1]) + x(g[2])) / 2" :y="y(i) + RH / 2 + 9" text-anchor="middle">{{ g[3] === 'idle' ? '' : g[0] }}</text>
        </g>
      </g>
      <text :x="LW" :y="H - 6" text-anchor="end" class="m">{{ unit }}</text>
      <g v-for="t in ticks" :key="t">
        <line :x1="x(t)" :y1="H - AX + 2" :x2="x(t)" :y2="H - AX + 14" class="ln" />
        <text :x="x(t)" :y="H - 6" text-anchor="middle" class="m">{{ t }}</text>
      </g>
    </svg>
  </Stepper>
</template>
