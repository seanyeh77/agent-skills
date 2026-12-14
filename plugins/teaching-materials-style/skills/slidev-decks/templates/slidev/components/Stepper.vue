<script setup>
import { computed } from 'vue'
import { useClicks } from '../utils/clicks.js'

// Step-by-step diagram frame: the slot receives s (1-based step), the caption and
// "Step x of y" sit under the drawing.
const props = defineProps({
  steps: { type: Number, default: 1 },
  captions: { type: Array, default: () => [] },
  width: { type: Number, default: 1400 },
  // Prints 示意 in the caption row, for invented numbers that could be read as measurements.
  // Dg, Gantt and ProcessStage pass it on: <Dg sample ... />
  sample: Boolean,
  // One muted line under the figure, only for older decks: a gloss goes in the caption that first uses the label.
  gloss: { type: String, default: '' },
})
const clk = useClicks('sd:' + props.captions.join('|'))
const s = computed(() => Math.min(clk.value, props.steps - 1) + 1)
</script>

<template>
  <div class="sd" :style="{ width: Math.max(width, 1400) + 'px', '--svg-w': width + 'px' }">
    <slot :s="s" />
    <div v-if="steps > 1 || captions.length || sample" class="sd-foot">
      <!-- Every caption takes part in the layout, so the height is that of the longest one at every step. -->
      <div class="sd-caps mv-stack">
        <p v-for="(c, k) in captions" :key="k" class="sd-cap mv-one" :class="{ cur: k === s - 1 }">{{ c }}</p>
      </div>
      <span v-if="sample" class="sd-sample">示意</span>
      <span v-if="steps > 1" class="sd-count">Step {{ s }} of {{ steps }}</span>
    </div>
    <p v-if="gloss" class="sd-gloss">{{ gloss }}</p>
  </div>
</template>

<style>
.sd-caps { flex: 1; }
.sd-sample { color: var(--ink-muted); font-size: 24px; white-space: nowrap; }
</style>
