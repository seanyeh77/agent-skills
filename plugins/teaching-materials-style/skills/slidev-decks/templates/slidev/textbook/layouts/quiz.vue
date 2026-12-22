<script setup>
import { useClicks } from '../utils/clicks.js'

// answer: index of the right option. Leave it out for a poll with no answer.
// ::given:: holds the data the question needs, so the slide never depends on another slide.
const props = defineProps({ chapter: String, near: Boolean, question: String, options: Array, answer: Number })
const clk = useClicks('quiz:' + props.question)
</script>

<template>
  <div class="slidev-layout tb-quiz" :class="{ near }">
    <div class="tb-chap">{{ chapter }}</div>
    <div v-if="!near" class="qz-q">{{ question }}</div>
    <div class="tb-center">
      <div class="qz-body">
        <div v-if="near" class="qz-q">{{ question }}</div>
        <div v-if="$slots.given" class="qz-given"><slot name="given" /></div>
        <div class="qz-opts" :class="{ five: options.length > 4 }">
          <div
            v-for="(o, i) in options"
            :key="i"
            class="qz-opt"
            :class="{ right: answer !== undefined && clk >= 1 && i === answer, dim: answer !== undefined && clk >= 1 && i !== answer }"
          >
            <span class="qz-k">{{ 'ABCDE'[i] }}</span>
            <span v-html="o" />
          </div>
        </div>
        <div v-if="$slots.default" class="qz-why" :class="{ on: answer === undefined || clk >= 1 }"><slot /></div>
      </div>
    </div>
  </div>
</template>
