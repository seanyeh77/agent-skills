<script setup>
import { useClicks } from '../utils/clicks.js'

// rows: [label, left, right] or [label, same] when both sides share one value.
const props = defineProps({ chapter: String, near: Boolean, corner: { type: String, default: '項目' }, left: String, right: String, rows: Array, reveal: Boolean })
const clk = useClicks('compare:' + props.left + props.right)
</script>

<template>
  <div class="slidev-layout tb-compare" :class="{ near }">
    <div class="tb-chap">{{ chapter }}</div>
    <slot v-if="!near" />
    <div class="tb-center">
      <div class="tb-group">
        <div v-if="near" class="tb-title"><slot /></div>
        <div class="cmp">
          <div class="cmp-h corner">{{ corner }}</div>
          <div class="cmp-h a">{{ left }}</div>
          <div class="cmp-h b">{{ right }}</div>
          <template v-for="(r, i) in rows" :key="i">
            <div class="cmp-k" :class="{ z: i % 2 === 1 }">{{ r[0] }}</div>
            <div v-if="r.length === 2" class="cmp-v same" :class="{ z: i % 2 === 1 }"><div class="cmp-in" :class="{ wait: reveal && clk <= i }" v-html="r[1]" /></div>
            <template v-else>
              <div class="cmp-v" :class="{ z: i % 2 === 1 }"><div class="cmp-in" :class="{ wait: reveal && clk <= i }" v-html="r[1]" /></div>
              <div class="cmp-v" :class="{ z: i % 2 === 1 }"><div class="cmp-in" :class="{ wait: reveal && clk <= i }" v-html="r[2]" /></div>
            </template>
          </template>
        </div>
        <slot name="foot" />
      </div>
    </div>
  </div>
</template>
