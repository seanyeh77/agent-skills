<script setup>
import { computed } from 'vue'
import { useClicks } from '../utils/clicks.js'
import { texHtml } from '../utils/tex.js'

// One margin note per click step; the last one stays after the final click.
// Every distinct note stays in the page, stacked in one grid cell, and only the current one is shown: a note is
// never drawn again, so the formulas in it ($...$, through KaTeX) are not taken for the previous note's moving.
// The old note fades out, then the new one fades in. The current one alone carries .tb-note-text, so an empty note
// still hides the note column (.tb-note:has(.tb-note-text:empty) in styles/index.css).
const props = defineProps({ notes: { type: Array, required: true } })
const clk = useClicks('note:' + props.notes.join('|'))
const uniq = computed(() => [...new Set(props.notes)])
const cur = computed(() => uniq.value.indexOf(props.notes[Math.min(clk.value, props.notes.length - 1)]))
</script>

<template>
  <div class="tb-note-stack">
    <p v-for="(n, i) in uniq" :key="i" :class="i === cur ? 'tb-note-text' : 'tb-note-off'" :aria-hidden="i !== cur"
      v-html="texHtml(n)" />
  </div>
</template>

<style>
.tb-note-stack { display: grid; }
.tb-note-stack > p { grid-area: 1 / 1; margin: 0; transition: opacity .2s .2s, visibility 0s .2s; }
.tb-note-stack > p.tb-note-off { opacity: 0; visibility: hidden; transition: opacity .2s, visibility 0s .2s; }
</style>
