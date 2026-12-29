<script setup>
import { computed, ref, watch } from 'vue'
import { useClicks } from '../utils/clicks.js'
import TypeText from './TypeText.vue'

// Step-by-step diagram frame: the slot receives s (1-based step), the caption and
// "Step x of y" sit under the drawing.
const props = defineProps({
  steps: { type: Number, default: 1 },
  captions: { type: Array, default: () => [] },
  width: { type: Number, default: 1400 },
  // Prints 數字為舉例 in the caption row, for invented numbers that could be read as measurements.
  // Dg, Gantt and ProcessStage pass it on: <Dg sample ... />
  sample: Boolean,
  // One muted line under the figure, only for older decks: a gloss goes in the caption that first uses the label.
  gloss: { type: String, default: '' },
})
const clk = useClicks('sd:' + props.captions.join('|'))
const s = computed(() => Math.min(clk.value, props.steps - 1) + 1)
// One step forward types the caption and the step number one character at a time. Going back or a jump shows
// them at once: `jumps` is part of their key, so TypeText starts again from the new text.
const jumps = ref(0)
watch(s, (now, old) => { if (now !== old + 1) jumps.value++ })
</script>

<template>
  <div class="sd" :style="{ width: Math.max(width, 1400) + 'px', '--svg-w': width + 'px' }">
    <slot :s="s" />
    <div v-if="steps > 1 || captions.length || sample" class="sd-foot">
      <!-- Every caption takes part in the layout, hidden, so the height is that of the longest one at every step;
           the visible caption lies over them in the same grid cell and types from one caption to the next. -->
      <div class="sd-caps mv-stack">
        <p v-for="(c, k) in captions" :key="k" class="sd-cap sd-ghost" aria-hidden="true">{{ c }}</p>
        <p v-if="captions.length" :key="'now' + jumps" class="sd-cap sd-now"><TypeText :text="captions[s - 1] ?? ''" /></p>
      </div>
      <span v-if="sample" class="sd-sample">數字為舉例</span>
      <span v-if="steps > 1" class="sd-count">Step <TypeText :key="jumps" :text="s" /> of {{ steps }}</span>
    </div>
    <p v-if="gloss" class="sd-gloss">{{ gloss }}</p>
  </div>
</template>

<style>
.sd-caps { flex: 1; position: relative; }
.sd-caps .sd-ghost { visibility: hidden; }
/* The visible caption takes no part in the layout: while it types, a mix of two captions can run Latin letters
   together into one word that wraps onto an extra line, which would push the whole figure up for a frame. */
.sd-caps .sd-now { position: absolute; top: 0; left: 0; right: 0; }
.sd-sample { color: var(--ink-muted); font-size: 24px; white-space: nowrap; }
</style>
