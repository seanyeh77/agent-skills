<script setup>
import { computed } from 'vue'
import { useClicks } from '../utils/clicks.js'
import { usePhases } from '../utils/phases.js'
import Stepper from './Stepper.vue'

// A command waits in the terminal while the slide goes inside the OS, one layer at a time: what the
// layer receives (top), what it works on (the slot), its result (bottom). The result then moves to
// the top and is what the next layer receives. At the end the terminal is back with the output.
const props = defineProps({
  captions: { type: Array, required: true }, // one per step: prompt, command typed, every layer, output
  history: { type: Array, default: () => [] }, // [{ cmd, out }] already in the terminal
  cmd: { type: String, required: true },
  output: { type: String, required: true },
  names: { type: Array, required: true }, // index on the left; names[0] is where the command runs
  values: { type: Array, required: true }, // values[0] goes into layer 1, values[k] is the result of layer k
  phases: { type: Array, required: true }, // number of phases of layer 1, 2, ...; the result appears in the last one
})
// Waits in ms: per typed character; before the first phase, while the value moves up and the layer
// fades in; before every later phase.
const TYPE = 15
const FIRST = 1050
const NEXT = 420

// Step: 0 prompt, 1 command typed, then one per layer, last output.
const end = props.phases.length + 2
const layerOf = (s) => (s >= 2 && s < end ? s - 1 : 0)
const clk = useClicks('ps:' + props.captions.join('|'))
const step = computed(() => Math.min(clk.value, end))
const layer = computed(() => layerOf(step.value))
const { phase, busy, quick } = usePhases(step, (s) => {
  if (s === 1) return Array(props.cmd.length).fill(TYPE)
  return layerOf(s) ? Array.from({ length: props.phases[layerOf(s) - 1] }, (_, n) => (n ? NEXT : FIRST)) : []
})
const typed = computed(() => [0, phase.value][step.value] ?? props.cmd.length)

// A value waits hidden at the bottom, is the result there, moves up as the next input, then fades.
function place(n) {
  const k = layer.value
  if (!k) return n < Math.max(step.value, 1) ? 'ps-in ps-off' : 'ps-off'
  if (n === k - 1) return 'ps-in'
  if (n === k) return phase.value === props.phases[k - 1] ? '' : 'ps-off'
  return n < k ? 'ps-in ps-off' : 'ps-off'
}
</script>

<template>
  <Stepper :steps="end + 1" :captions="captions" :width="1760" :data-busy="busy ? '' : null">
    <div class="ps" :class="{ 'ps-quick': quick }">
      <div class="term big ps-term" :class="{ 'ps-off': layer }">
        <div class="term-bar"><i /><i /><i /></div>
        <pre class="term-body"><template v-for="(h, k) in history" :key="k"><div><span class="term-pr">$</span> {{ h.cmd }}</div><div>{{ h.out }}</div></template><div><span class="term-pr">$</span> {{ cmd.slice(0, typed) }}<span v-if="typed < cmd.length" class="caret" /></div><div v-if="step === end" class="ps-show">{{ output }}</div><div v-if="step === end" class="ps-show"><span class="term-pr">$</span> <span class="caret" /></div><div v-else-if="typed === cmd.length"><span class="caret" /></div></pre>
      </div>

      <div class="ps-inside" :class="{ 'ps-off': !layer }">
        <div class="ps-index"><div v-for="(n, k) in names" :key="n" :class="{ 'ps-cur': k === layer }">{{ n }}</div></div>
        <div class="ps-stage">
          <div v-for="(v, n) in values" :key="n" class="ps-value" :class="place(n)">{{ v }}</div>
          <slot :layer="layer" :phase="phase" />
        </div>
      </div>
    </div>
  </Stepper>
</template>

<style>
.ps { position: relative; width: 1760px; height: 620px; }
.ps .ps-off { opacity: 0; }
.ps-term, .ps-inside { position: absolute; inset: 0; transition: opacity .5s; }
.ps .ps-term { width: 100%; }
.ps .term-body { font-size: 40px; line-height: 70px; padding: 36px 48px; }
.ps .term .caret { width: 20px; height: 42px; vertical-align: -7px; }
.ps-index { position: absolute; left: 0; top: 44px; font-size: 28px; line-height: 84px; color: var(--ink-muted); white-space: nowrap; }
.ps-index div { transition: color .4s; }
.ps-index .ps-cur { color: var(--accent-text); font-weight: 700; }
.ps-stage { position: absolute; left: 480px; top: 0; width: 1280px; height: 620px; font-family: var(--font-mono); }
.ps .ps-value { position: absolute; left: 0; top: 0; font-family: var(--font-sans); font-variant-numeric: tabular-nums; font-size: 72px; line-height: 90px; font-weight: 600; white-space: nowrap; transform-origin: 0 0; color: var(--accent-text); transform: translateY(500px); transition: opacity .35s, color .5s; }
.ps .ps-value.ps-in { transform: scale(.56); color: var(--ink); }

/* Parts for the slot. Positions come from the slide; ps-off hides a part. */
.ps .ps-work { position: absolute; inset: 0; transition: opacity .35s .6s; } /* one layer; after the value has moved to the top */
.ps .ps-work.ps-off { transition: opacity .15s; }
.ps.ps-quick .ps-work { transition-delay: 0s; }
.ps .ps-cell { position: absolute; height: 96px; box-sizing: border-box; border: 2px solid #1a1a1a; background: #e7e7e7; color: #1a1a1a; display: flex; align-items: center; justify-content: center; font-size: 38px; }
.ps .ps-cell.ps-found { background: #fff; border: 5px solid var(--accent); }
.ps .ps-mark { position: absolute; left: 0; top: 0; height: 96px; box-sizing: border-box; border: 5px solid var(--accent); } /* moves by transform */
.ps .ps-note { position: absolute; left: 0; font-size: 32px; line-height: 48px; color: var(--ink-muted); }
.ps .ps-note.ps-ink { font-size: 36px; color: var(--ink); }
.ps .ps-arrow { position: absolute; background: #333; }
.ps .ps-arrow.ps-right { height: 3px; }
.ps .ps-arrow.ps-down { width: 3px; }
.ps .ps-arrow::after { content: ''; position: absolute; border: 11px solid transparent; }
.ps .ps-arrow.ps-right::after { right: -8px; top: -9.5px; border-right: 0; border-left: 18px solid #333; }
.ps .ps-arrow.ps-down::after { bottom: -8px; left: -9.5px; border-bottom: 0; border-top: 18px solid #333; }
.ps :is(.ps-cell, .ps-mark, .ps-note, .ps-arrow) { transition: opacity .3s, background-color .3s; }
@media (prefers-reduced-motion: no-preference) {
  .ps:not(.ps-quick) .ps-mark { transition: opacity .3s, transform .35s cubic-bezier(.4, 0, .2, 1); }
  .ps:not(.ps-quick) .ps-value.ps-in { transition: opacity .35s, color .5s, transform .6s .05s cubic-bezier(.4, 0, .2, 1); }
  .ps:not(.ps-quick) .ps-value.ps-in.ps-off { transition: opacity .12s; }
  .ps:not(.ps-quick) .ps-arrow { transition: opacity .1s, transform .35s ease-out; }
  .ps .ps-arrow.ps-right { transform-origin: 0 50%; }
  .ps .ps-arrow.ps-down { transform-origin: 50% 0; }
  .ps:not(.ps-quick) .ps-arrow.ps-right.ps-off { transform: scaleX(0); }
  .ps:not(.ps-quick) .ps-arrow.ps-down.ps-off { transform: scaleY(0); }
  .ps:not(.ps-quick) .ps-show { animation: ps-show .3s .6s both; }
}
@media (prefers-reduced-motion: reduce) {
  .ps, .ps * { transition: none !important; }
}
@keyframes ps-show { from { opacity: 0; } }
</style>
