<script setup>
import { computed } from 'vue'
import { useClicks } from '../utils/clicks.js'
import { hlJson } from '../utils/hl.js'

// A piece of JSON in colour, one part marked per click: the format of a message, a record or a settings file.
// src: the text, or its lines. Show a real one: a script writes it to components/samples.json, and the script setup
//   block of the slide imports it.
// parts: per step, the opening included, the first characters of the lines to mark, without the indentation;
//   [] marks nothing. In the attribute write &quot; for ".
// title: who sends what. size: font size in px; lines are not wrapped.
const props = defineProps({
  src: { type: [String, Array], required: true },
  title: { type: String, required: true },
  parts: { type: Array, default: () => [[]] },
  size: { type: Number, default: 28 },
})
const clk = useClicks('json:' + props.title)
const part = computed(() => props.parts[Math.min(clk.value, props.parts.length - 1)])
const lines = computed(() => {
  const text = [].concat(props.src).join('\n'), html = hlJson(text)
  return text.split('\n').map((l, i) => ({ start: l.trim(), html: html[i] }))
})
const on = (l) => part.value.some((p) => l.start.startsWith(p))
</script>

<template>
  <div class="jd">
    <div class="jd-title">{{ title }}</div>
    <pre :style="{ fontSize: size + 'px' }"><div v-for="(l, i) in lines" :key="i" :class="{ on: on(l) }" v-html="l.html || ' '" /></pre>
  </div>
</template>

<style>
.jd { width: 100%; border: 1.5px solid var(--line); background: var(--surface); }
.jd-title { padding: 12px 28px; border-bottom: 1.5px solid var(--line); background: var(--surface-sub); font-size: 26px; font-weight: 600; }
.jd pre { margin: 0; padding: 18px 0; background: none; font-family: var(--font-mono); line-height: 1.42; }
.jd pre div { padding: 0 28px; white-space: pre; color: var(--ink-muted); transition: background-color .35s; }
.jd pre div.on { background: var(--accent-soft); font-weight: 600; }
.jd .t-jkey { color: var(--code-keyword); }
.jd .t-jstr { color: var(--code-constant); }
.jd .t-jnum { color: var(--warning-text); }
@media (prefers-reduced-motion: reduce) { .jd pre div { transition: none; } }
</style>
