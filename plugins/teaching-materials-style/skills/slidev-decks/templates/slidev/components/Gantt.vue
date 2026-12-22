<script setup>
import { computed } from 'vue'
import { useClicks } from '../utils/clicks.js'
import Stepper from './Stepper.vue'

// Step-by-step Gantt chart. segs: [[label, start, end]]; show: number of segments
// visible at each step (default: one more per step); captions: one line per step.
// The newest segment of each step is outlined in the accent color.
const props = defineProps({
  segs: { type: Array, required: true },
  show: { type: Array, default: null },
  captions: { type: Array, default: () => [] },
  unit: { type: String, default: 'ms' },
  colors: { type: Object, default: () => ({}) },
  // info: parameters the chart uses, shown above the chart, its right edge on the chart's right edge (x = 1580; .gantt-info in styles/index.css): { head: ['', 'P1', ...], rows: [['Burst (ms)', 7, ...]] }
  info: { type: Object, default: null },
  // waiting: adds the rows Completion and Waiting to info (its rows must be arrival and burst). Both are computed from
  // segs, and the values of a process appear with the segment that completes it.
  waiting: Boolean,
  // state: remaining time at each decision point, drawn as a matrix aligned with the time axis.
  // { label, rows: ['P1', ...], cols: [{ t, vals: [7, '', ...], pick: 0 }] }; column k appears at step k + 1.
  // '' leaves a cell empty (not arrived yet); text such as 'done' is drawn muted.
  state: { type: Object, default: null },
})
const clk = useClicks('gantt:' + props.captions.join('|'))
const steps = computed(() => props.show || props.segs.map((_, i) => i + 1))
const s = computed(() => Math.min(clk.value, steps.value.length - 1))
const n = computed(() => steps.value[s.value])
const X0 = props.state ? 200 : 20, W = 1580 - X0, Y = 24, H = props.state ? 72 : 120
// Matrix under the axis: first row centre MY, row pitch RP, cell box CW x CH.
const MY = Y + H + 130, RP = 50, CW = 84, CH = 42
const VH = computed(() => (props.state ? MY + props.state.rows.length * RP : 250))
// The marker above the newest segment; before the first one it waits there, hidden.
const mark = computed(() => props.segs[Math.max(n.value, 1) - 1])
const T = computed(() => Math.max(...props.segs.map((g) => g[2])))
const x = (t) => X0 + (t / T.value) * W
const ticks = computed(() => {
  const ts = [...new Set(props.segs.flatMap((g) => [g[1], g[2]]))].sort((a, b) => a - b)
  let last = -1e9, row = 0
  return ts.map((t) => {
    row = x(t) - last < 64 ? 1 - row : 0
    last = x(t)
    return { t, row, on: props.segs.slice(0, n.value).some((g) => g[1] === t || g[2] === t) }
  })
})
const results = computed(() => (props.waiting ? props.info.head.slice(1).map((p, i) => {
  const last = props.segs.findLastIndex((g) => g[0] === p), end = props.segs[last][2]
  return { done: last < n.value, cur: n.value > 0 && last === n.value - 1, end, wait: end - props.info.rows[0][i + 1] - props.info.rows[1][i + 1] }
}) : []))
const fill = (l) => props.colors[l] || (l === 'idle' ? '#ffffff' : '#adf0c7')
</script>

<template>
  <Stepper class="gantt" :steps="steps.length" :captions="captions" :width="1600">
    <table v-if="info" class="rt sm gantt-info">
      <thead><tr><th v-for="(h, j) in info.head" :key="j">{{ h }}</th></tr></thead>
      <tbody><tr v-for="(r, i) in info.rows" :key="i"><td v-for="(c, j) in r" :key="j" :class="{ num: j > 0 }">{{ c }}</td></tr>
        <tr v-for="[label, key] in waiting ? [['Completion (ms)', 'end'], ['Waiting (ms)', 'wait']] : []" :key="key">
          <td>{{ label }}</td>
          <td v-for="(r, j) in results" :key="j" class="num gt-res" :class="{ cur: r.cur }"><div class="rt-in" :class="{ wait: !r.done }">{{ r[key] }}</div></td>
        </tr>
      </tbody>
    </table>
    <svg :viewBox="`0 0 1600 ${VH}`" width="1600" role="img" aria-label="Gantt chart">
      <rect :x="X0" :y="Y" :width="W" :height="H" class="plain" />
      <g v-for="(g, i) in segs" :key="i" class="f" :class="{ off: i >= n }">
        <rect :x="x(g[1])" :y="Y" :width="x(g[2]) - x(g[1])" :height="H" :style="{ fill: fill(g[0]) }" class="seg" />
        <text :x="(x(g[1]) + x(g[2])) / 2" :y="Y + H / 2 + 9" text-anchor="middle" class="b">{{ g[0] === 'idle' ? '' : g[0] }}</text>
      </g>
      <rect :y="Y - 12" height="8" class="hlbar mv-x" :class="{ off: n === 0 }" :style="{ x: x(mark[1]) - 1 + 'px', width: x(mark[2]) - x(mark[1]) + 2 + 'px' }" />
      <g v-for="k in ticks" :key="k.t" class="f" :class="{ off: !k.on && k.t !== 0 }">
        <line :x1="x(k.t)" :y1="Y + H" :x2="x(k.t)" :y2="Y + H + 14 + k.row * 34" class="ln" />
        <text :x="x(k.t)" :y="Y + H + 44 + k.row * 34" text-anchor="middle" class="m">{{ k.t }}</text>
      </g>
      <g v-if="state">
        <text x="20" :y="MY - RP + 8" class="lbl">{{ state.label }}</text>
        <g v-for="(r, i) in state.rows" :key="r">
          <line :x1="20" :y1="MY + i * RP + RP / 2" :x2="1580" :y2="MY + i * RP + RP / 2" class="gt-grid" />
          <text x="20" :y="MY + i * RP + 9" class="b">{{ r }}</text>
        </g>
        <line :x1="20" :y1="MY - RP / 2" :x2="1580" :y2="MY - RP / 2" class="gt-grid" />
        <g v-for="(c, k) in state.cols" :key="k" class="f" :class="{ off: k >= s }">
          <rect :x="x(c.t) - CW / 2" :y="MY + c.pick * RP - CH / 2" :width="CW" :height="CH"
            class="pick" :class="{ cur: k === s - 1 }" />
          <text v-for="(v, i) in c.vals" :key="i" :x="x(c.t)" :y="MY + i * RP + 9" text-anchor="middle"
            :class="typeof v === 'number' ? (i === c.pick ? 'b on' : 'm') : 'm muted'">{{ v }}</text>
        </g>
      </g>
    </svg>
  </Stepper>
</template>

<style scoped>
.gt-res { transition: background-color .35s; }
.gt-res.cur { background: var(--accent-soft); }
.seg { stroke: #1a1a1a; stroke-width: 2; }
.hlbar { fill: var(--accent); }
.gt-grid { stroke: var(--line); stroke-width: 1.5; }
.pick { fill: var(--surface); stroke: var(--line-strong); stroke-width: 1.5; }
.pick.cur { fill: var(--accent-soft); stroke: var(--accent); stroke-width: 2.5; }
.on { fill: var(--accent-text); }
.muted { fill: var(--ink-muted); }
.lbl { fill: var(--ink-muted); }
</style>
