<script setup>
// The state of an algorithm beside its program (the code block in the default slot): locks, queues, connection states.
// Left: the shared variables and
// one band per area; every process keeps its own column and moves up or down between the bands. Right: the code, whose
// line highlight takes the same clicks. Every list has one entry per step, the opening included.
//   vars   [{ name, at: ['1', '1', '0'] }]; an array as value is drawn as one cell per element, with its index below
//   areas  ['Without mutex', 'Holding mutex', 'Waiting on cond']   two to five; more than three make the bands lower
//   procs  [{ name, place: [0, 1, 2], info: ['', 'x is 1', 'asleep'], late: [2] }]   late: steps in which it moves second
//   acts   ['', 'T1', ['T1', 'T2']]   the processes whose lines are highlighted, framed in the accent
// The slot `stage` (with s, the step from 1) replaces the variables and the bands by another drawing, 740 px wide.
import { computed } from 'vue'
import Stepper from './Stepper.vue'
import TypeText from './TypeText.vue'
const props = defineProps({
  vars: { type: Array, default: () => [] },
  areas: { type: Array, default: () => [] },
  procs: { type: Array, default: () => [] },
  acts: { type: Array, default: () => [] },
  captions: { type: Array, required: true },
})
const n = Math.max(props.areas.length, 1), W = 740, GAP = 14, LABEL = 256, CARD_H = 72, PAD = 14
const BAND = Math.min(160, Math.floor((508 - GAP * (n - 1)) / n)), AH = n * BAND + (n - 1) * GAP
const colW = computed(() => (W - LABEL - PAD) / props.procs.length)
const cells = (v, s) => [].concat(v.at[s - 1])
const cellW = (v) => Math.max(...v.at.flat().map((t) => t.length)) * 18 + 44 + 'px'
const place = (p, i, s) => ({
  left: LABEL + i * colW.value + 'px',
  width: colW.value - PAD + 'px',
  height: CARD_H + 'px',
  top: (BAND - CARD_H) / 2 + 'px',
  transform: `translateY(${p.place[s - 1] * (BAND + GAP)}px)`,
  transitionDelay: p.late?.includes(s - 1) ? '.7s, 0s, 0s' : '0s',
})
</script>

<template>
  <Stepper v-slot="{ s }" :steps="captions.length" :captions="captions" :width="1760">
    <div class="sc">
      <slot v-if="$slots.stage" name="stage" :s="s" />
      <div v-else class="sc-stage" :style="{ width: W + 'px' }">
        <div class="sc-vars" :class="{ indexed: vars.some((v) => Array.isArray(v.at[0])) }">
          <div v-for="v in vars" :key="v.name" class="sc-var">
            <span class="sc-name">{{ v.name }}</span>
            <div class="sc-cells">
              <span v-for="(c, i) in cells(v, s)" :key="i" class="sc-cell" :style="{ width: cellW(v) }"><TypeText :text="c" /><small v-if="Array.isArray(v.at[0])">{{ i }}</small></span>
            </div>
          </div>
        </div>
        <div class="sc-areas">
          <!-- The bands are containers of the cards that move through them, drawn in SVG like the other diagrams. -->
          <svg :viewBox="`0 0 ${W} ${AH}`" :width="W" :height="AH">
            <g v-for="(a, i) in areas" :key="a">
              <rect x="1" :y="i * (BAND + GAP) + 1" :width="W - 2" :height="BAND - 2" class="sc-band" />
              <text x="16" :y="i * (BAND + GAP) + BAND / 2 + 9" class="sc-area">{{ a }}</text>
            </g>
          </svg>
          <div v-for="(p, i) in procs" :key="p.name" class="sc-proc" :class="{ now: [].concat(acts[s - 1]).includes(p.name) }" :style="place(p, i, s)">
            <b>{{ p.name }}</b><span><TypeText :text="p.info[s - 1]" /></span>
          </div>
        </div>
      </div>
      <div class="sc-code"><slot /></div>
    </div>
  </Stepper>
</template>

<style>
.sc { display: grid; grid-template-columns: 740px minmax(0, 1fr); gap: 44px; align-items: center; }
.sc-vars { display: flex; gap: 56px; margin-bottom: 22px; }
.sc-var { display: flex; align-items: center; gap: 16px; font-family: var(--tb-mono); font-size: 30px; color: #1a1a1a; }
.sc-vars.indexed { margin-bottom: 46px; }
.sc-cells { display: flex; }
.sc-cells .sc-cell + .sc-cell { margin-left: -2px; }
.sc-cell { position: relative; }
.sc-cell small { position: absolute; top: 60px; font-size: 22px; line-height: 30px; color: var(--ink-muted); }
.sc-name { font-weight: 600; }
.sc-cell { box-sizing: border-box; height: 60px; display: flex; align-items: center; justify-content: center; background: #6eea9e; border: 2px solid #1a1a1a; }
.sc-areas { position: relative; }
.sc-areas svg { display: block; }
.sc-band { fill: #e7e7e7; stroke: #1a1a1a; stroke-width: 2; }
.sc-area { font-size: 24px; font-weight: 600; fill: #1a1a1a; }
.sc-proc { position: absolute; box-sizing: border-box; display: flex; align-items: center; justify-content: space-between; padding: 0 16px; background: #adf0c7; border: 2px solid #1a1a1a; font-size: 28px; color: #1a1a1a; transition: transform .7s ease-in-out, border-color .35s, box-shadow .35s; }
.sc-proc.now { border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent); }
.sc-proc span { font-family: var(--tb-mono); font-size: 24px; }
.slidev-layout .sc-code pre.slidev-code, .slidev-layout .sc-code .slidev-code { line-height: 1.45 !important; padding-top: 18px !important; padding-bottom: 18px !important; }
</style>
