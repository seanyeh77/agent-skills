<script setup>
import { computed } from 'vue'
import { useClicks } from '../utils/clicks.js'

// Horizontal bars that grow from zero, one group of rows per click: sizes or shares to compare.
// rows: [{ name, note, v, t }]. note: a few words after the name, optional. t: text in the bar instead of the
//   number after it, for a state such as 完成; the bar then has a border, so that an empty one shows too.
// groups: rows that appear per step, the opening included: [2, 2, 2]. clicks in the frontmatter = groups - 1.
// max: value of a full bar, by default the largest one. unit: printed after every number.
const props = defineProps({
  rows: { type: Array, required: true },
  groups: { type: Array, default: null },
  max: { type: Number, default: 0 },
  unit: { type: String, default: '' },
})
const clk = useClicks('bars:' + props.rows.map((r) => r.name).join('|'))
const groups = computed(() => props.groups ?? [props.rows.length])
const shown = computed(() => groups.value.slice(0, clk.value + 1).reduce((a, b) => a + b, 0))
const full = computed(() => props.max || Math.max(...props.rows.map((r) => r.v)))
const part = (r) => r.v / full.value
const notes = computed(() => props.rows.some((r) => r.note))
const label = (r) => r.t ?? r.v.toLocaleString('en-US') + (props.unit && ' ' + props.unit)
</script>

<template>
  <div class="bars" :class="{ notes }">
    <template v-for="(r, i) in rows" :key="r.name">
      <b>{{ r.name }}</b>
      <span v-if="notes">{{ r.note }}</span>
      <div class="bars-track" :class="{ full: r.t }">
        <i :style="{ transform: `scaleX(${i < shown ? part(r) : 0})` }" />
        <em :class="{ off: i >= shown }" :style="{ left: r.t ? '20px' : `calc(${100 * part(r)}% + 16px)` }">{{ label(r) }}</em>
      </div>
    </template>
  </div>
</template>

<style>
.bars { display: grid; grid-template-columns: max-content 1fr; gap: 26px 40px; align-items: center; width: 1700px; max-width: 100%; margin: 20px 0 36px; font-size: 32px; }
.bars.notes { grid-template-columns: max-content max-content 1fr; }
.bars > :is(b, span) { white-space: nowrap; }
.bars > b { font-weight: 700; }
.bars > span { font-size: 30px; }
.bars-track { position: relative; height: 64px; margin-right: 200px; }
.bars-track.full { margin-right: 0; border: 2px solid #1a1a1a; }
.bars-track i { position: absolute; inset: 0; background: #6eea9e; transform-origin: 0 50%; transition: transform .8s cubic-bezier(.2, .7, .2, 1); }
.bars-track em { position: absolute; top: 50%; transform: translateY(-50%); font-style: normal; font-size: 30px; white-space: nowrap; color: #171512; font-variant-numeric: tabular-nums; transition: opacity .35s .5s; }
.bars-track em.off { opacity: 0; transition: opacity .2s; }
@media (prefers-reduced-motion: reduce) { .bars-track :is(i, em, em.off) { transition: none; } }
</style>
