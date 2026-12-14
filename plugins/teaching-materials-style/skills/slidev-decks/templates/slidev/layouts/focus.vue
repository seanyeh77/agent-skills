<script setup>
import { computed } from 'vue'
import { useClicks } from '../utils/clicks.js'

// Focus layout: one item at a time, large. The full list sits on the left as a
// vertical index; click n brings item n into the main panel.
// items: [{ label?, title, code?, text }]
const props = defineProps({ chapter: String, items: { type: Array, required: true }, numbered: Boolean })
const clk = useClicks('focus:' + props.items.map((i) => i.title).join('|'))
const cur = computed(() => Math.min(clk.value, props.items.length - 1))
</script>

<template>
  <div class="slidev-layout tb-focus">
    <div class="tb-chap">{{ chapter }}</div>
    <slot />
    <div class="fc">
      <ol class="fc-index">
        <li v-for="(it, i) in items" :key="i" :class="{ on: i === cur, done: i < cur }">
          <span class="fc-n">{{ numbered ? i + 1 : String(i + 1).padStart(2, '0') }}</span>
          <span class="fc-t" :data-t="it.title">{{ it.title }}</span>
        </li>
      </ol>
      <!-- Every item takes part in the layout, so the column is as high as the highest one on every click. -->
      <div class="fc-stack mv-stack">
        <div v-for="(it, i) in items" :key="i" class="fc-main mv-one" :class="{ cur: i === cur }">
          <div v-if="it.label" class="fc-label">{{ it.label }}</div>
          <div class="fc-title">{{ it.title }}</div>
          <code v-if="it.code" class="fc-code">{{ it.code }}</code>
          <div class="fc-text" v-html="it.text" />
        </div>
      </div>
    </div>
  </div>
</template>
