<script setup>
import { useClicks } from '../utils/clicks.js'
import { texHtml } from '../utils/tex.js'

// Rows reveal their values one per click; the first `keep` columns stay visible from the start.
// start: clicks already used before this table. hl: highlight the rows revealed last.
// groups: rows revealed by each click, for example [1, 3] shows the first row alone and the other three together.
const props = defineProps({
  head: { type: Array, required: true },
  rows: { type: Array, required: true },
  start: { type: Number, default: 0 },
  hl: { type: Boolean, default: true },
  keep: { type: Number, default: 1 },
  num: { type: Array, default: () => [] },
  groups: { type: Array, default: null },
})
const upto = (k) => (props.groups ? props.groups.slice(0, Math.max(k, 0)).reduce((a, b) => a + b, 0) : Math.max(k, 0))
const clk = useClicks('rt:' + props.head.join('|') + props.rows.length)
const shown = (i) => i < upto(clk.value - props.start)
const cur = (i) => props.hl && clk.value - props.start > 0 && i >= upto(clk.value - props.start - 1) && i < upto(clk.value - props.start)
</script>

<template>
  <table class="rt">
    <thead>
      <tr><th v-for="(h, i) in head" :key="i" :class="{ num: num.includes(i) }" v-html="texHtml(h)" /></tr>
    </thead>
    <tbody>
      <tr v-for="(r, i) in rows" :key="i" :class="{ cur: cur(i) }">
        <td v-for="(c, j) in r" :key="j" :class="{ num: num.includes(j) }"><div class="rt-in" :class="{ wait: j >= keep && !shown(i) }" v-html="texHtml(c)" /></td>
      </tr>
    </tbody>
  </table>
</template>
