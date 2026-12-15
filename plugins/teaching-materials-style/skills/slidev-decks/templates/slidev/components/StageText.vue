<script setup>
// Text of a cell in a ProcessStage group (.ps-work) that fades in and out with the steps.
// Text that changes while its group stays in view types one character at a time (TypeText). Text that only appears or
// disappears with its group fades with it: while the group is hidden (on is false) the cell keeps the text it had,
// so a group that fades out does not type its text away; when the group comes back, its text shows at once.
//   on    whether the group is shown: the negation of the group's ps-off condition
//   jump  ProcessStage's slot prop; it changes on a step reached other than by one click forward, and then a shown
//         group shows its text at once (going back, entering the slide)
// <StageText :on="layer === 2" :jump="jump" :text="phase < 2 ? '' : 'empty'" />
import { ref, watch } from 'vue'
import TypeText from './TypeText.vue'

const props = defineProps({
  text: { type: [String, Number], default: '' },
  on: { type: Boolean, required: true },
  jump: { type: Number, default: 0 },
})
const str = () => String(props.text ?? '')
const held = ref(str())
const fresh = ref(0) // a new TypeText shows its text at once
watch([() => props.on, str, () => props.jump], ([on, text, jump], [wasOn, , wasJump]) => {
  if (!on) return
  if (!wasOn || jump !== wasJump) fresh.value++
  held.value = text
})
</script>

<template><TypeText :key="fresh" :text="held" /></template>
