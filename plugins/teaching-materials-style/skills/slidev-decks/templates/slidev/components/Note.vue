<script setup>
import { computed } from 'vue'
import { useClicks } from '../utils/clicks.js'

// One margin note per click step; the last one stays after the final click.
const props = defineProps({ notes: { type: Array, required: true } })
const clk = useClicks('note:' + props.notes.join('|'))
const text = computed(() => props.notes[Math.min(clk.value, props.notes.length - 1)])
</script>

<template>
  <Transition name="tb-fade" mode="out-in">
    <p :key="text" class="tb-note-text" v-html="text" />
  </Transition>
</template>
