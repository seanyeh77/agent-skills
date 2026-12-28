<script setup>
import { computed } from 'vue'
import '../utils/copy.js'
import { hlJson } from '../utils/hl.js'

// A piece of JSON from a file, one part marked per click: the format of a message, a record or a settings file.
// It is Slidev's own code block (CodeBlockWrapper), so colours, marks, title and copy button are those of a ```json fence:
// the marked lines keep their colours and get the band, the others turn gray; with nothing marked, all are in colour.
// Use a fence for JSON that is written in the slide. This one is for text that a script wrote, and finds the lines by
// their words instead of their numbers.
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
const text = computed(() => [].concat(props.src).join('\n'))
// the inner span: the theme turns the spans of a line gray, so the brackets and commas need one too
const html = computed(() => hlJson(text.value).map((l) => `<span class="line"><span>${l}</span></span>`).join('\n'))
const ranges = computed(() => {
  const lines = text.value.split('\n').map((l) => l.trim())
  return props.parts.map((part) => {
    const on = lines.flatMap((l, i) => (part.some((p) => l.startsWith(p)) ? [i + 1] : []))
    if (part.length && !on.length) console.warn(`JsonDoc "${props.title}": no line starts with ${part.join(' or ')}`)
    return on.join(',') || 'all'
  })
})
</script>

<template>
  <CodeBlockWrapper class="jd" :title="title" :ranges="ranges" :at="1" :lines="false">
    <pre class="shiki slidev-code" data-fit="1" :style="`font-size: ${size}px !important`"><code v-html="html" /></pre>
  </CodeBlockWrapper>
</template>

<style>
.jd { width: 100%; }
.slidev-layout .jd pre.slidev-code { padding-top: 18px !important; padding-bottom: 18px !important; line-height: 1.42 !important; }
/* the colours of github-light, the theme of the code blocks (setup/shiki.ts) */
.jd .line { --shiki-light: #24292e; }
.jd .t-jkey, .jd .t-jnum { --shiki-light: #005cc5; }
.jd .t-jstr { --shiki-light: #032f62; }
</style>
