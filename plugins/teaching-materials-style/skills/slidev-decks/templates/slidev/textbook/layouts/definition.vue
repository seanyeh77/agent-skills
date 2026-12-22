<script setup>
import { computed } from 'vue'
import { useSlideContext } from '@slidev/client'
import { useClicks } from '../utils/clicks.js'

// With `clicks: 1` in the slide's frontmatter the example appears on the first click,
// so the audience reads the meaning first. Without it the example is shown from the start.
const props = defineProps({ chapter: String, term: String, kind: String })
const { $frontmatter } = useSlideContext()
const clk = useClicks('def:' + props.term)
const pending = computed(() => Number($frontmatter.clicks || 0) >= 1 && clk.value < 1)
</script>

<template>
  <div class="slidev-layout tb-def">
    <div class="tb-chap">{{ chapter }}</div>
    <div class="def-grid">
      <div class="def-term">
        <div class="def-kind">{{ kind }}</div>
        <div class="def-word">{{ term }}</div>
      </div>
      <div class="def-body">
        <slot />
        <div v-if="$slots.example" class="def-ex" :class="{ pending }">
          <div class="def-ex-label">EXAMPLE</div>
          <slot name="example" />
        </div>
      </div>
    </div>
  </div>
</template>

<style>
.def-ex { transition: opacity 0.4s; }
.def-ex.pending { opacity: 0; visibility: hidden; }
</style>
