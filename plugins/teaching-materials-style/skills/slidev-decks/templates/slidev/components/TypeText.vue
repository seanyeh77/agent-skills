<script setup>
// Renders text that changes one character at a time when `text` changes (utils/typetext.js).
// Works inside SVG <text>, <tspan>, HTML elements: it renders a bare text node.
// <text :x="..." :y="..."><TypeText :text="label" /></text>
import { useTypedText } from '../utils/typetext.js'
const props = defineProps({ text: { type: [String, Number], default: '' } })
const shown = useTypedText(() => String(props.text ?? ''))
</script>

<template>{{ shown }}</template>
