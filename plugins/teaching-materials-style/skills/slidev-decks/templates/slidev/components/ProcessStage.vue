<script setup>
import { computed, ref, watch } from 'vue'
import { useClicks } from '../utils/clicks.js'
import { usePhases } from '../utils/phases.js'
import Stepper from './Stepper.vue'

// A command waits in the terminal while the slide goes inside the OS, one layer at a time: what the
// layer receives (top), what it works on (the slot), its result (bottom). The result then moves to
// the top and is what the next layer receives. At the end the terminal is back with the output.
// With `calls` the command makes several calls: the terminal comes back after each one with the lines
// printed so far, and the next call starts with its own input.
const props = defineProps({
  captions: { type: Array, required: true }, // one per step: prompt, command typed, every layer, output
  history: { type: Array, default: () => [] }, // [{ cmd, out }] already in the terminal
  cmd: { type: String, required: true },
  output: { type: String, default: '' }, // not used with calls
  names: { type: Array, required: true }, // index on the left; names[0] is where the command runs
  values: { type: Array, required: true }, // values[0] goes into layer 1, values[k] is the result of layer k
  calls: { type: Array, default: null }, // [{ name, layers, input, out: [line, ...] }]
  // number of phases of layer 1, 2, ...; the result appears in the last one. An array instead of a number
  // gives a layer one click per entry, each with that many phases; the result appears in the last click.
  phases: { type: Array, required: true },
})
// Waits in ms: per typed character; before the first phase, while the value moves up and the layer
// fades in; before every later phase.
const TYPE = 15
const FIRST = 1050
const NEXT = 420
const LINE = 900 // before every later line that a call prints

// Without calls everything is one call that starts with values[0] and prints the output.
const calls = props.calls ?? [{ layers: props.phases.length, input: props.values[0], out: [props.output] }]
const per = props.phases.map((p) => (Array.isArray(p) ? p : [p])) // layer -> phases of each of its clicks
const last = (l) => per[l - 1].at(-1) // phases of the click that shows the result
// Step: 0 prompt, 1 command typed, then per call one for every layer and one for the terminal.
const layerAt = [0, 0] // step -> layer, 0 in the terminal
const subAt = [0, 0] // step -> click within its layer
const callAt = [-1, -1] // step -> call whose layer it is, -1 in the terminal
const printed = [] // call -> step that prints its lines
const items = [] // every value: { text, call, from: layer it is the result of, to: layer that receives it }
let n0 = 0
for (const [call, c] of calls.entries()) {
  items.push({ text: c.input, call, from: n0, to: n0 + 1 })
  for (let n = 0; n < c.layers; n++) {
    ++n0
    per[n0 - 1].forEach((_, k) => { layerAt.push(n0); subAt.push(k); callAt.push(call) })
    items.push({ text: props.values[n0], call, from: n0, to: n0 + 1 })
  }
  printed.push(layerAt.length)
  layerAt.push(0)
  subAt.push(0)
  callAt.push(-1)
}
const end = layerAt.length - 1
const layerOf = (s) => layerAt[s]
// Index on the left: names, or with calls a heading for each call and its layers below it.
const index = props.calls
  ? items.map((v, n) => (v.call === items[n - 1]?.call ? { text: props.names[v.from], k: v.from } : { text: calls[v.call].name, k: -1 }))
  : props.names.map((text, k) => ({ text, k }))
const clk = useClicks('ps:' + props.captions.join('|'))
const step = computed(() => Math.min(clk.value, end))
const layer = computed(() => layerOf(step.value))
const sub = computed(() => subAt[step.value])
const lastSub = (l) => sub.value === per[l - 1].length - 1
const { phase, busy, quick } = usePhases(step, (s) => {
  if (s === 1) return Array(props.cmd.length).fill(TYPE)
  if (printed.includes(s)) return calls[printed.indexOf(s)].out.slice(1).map(() => LINE)
  return layerOf(s) ? Array.from({ length: per[layerOf(s) - 1][subAt[s]] }, (_, n) => (n || subAt[s] ? NEXT : FIRST)) : []
})
// at(l, n): is this layer l, from phase n on? The slot asks with it, not with phase alone: a part of
// another layer that tests `phase < n` stays on under its hidden .ps-work and shows for a moment when
// the layer comes back (the .6 s delay of .ps-work hides that going forward, not going back).
const at = (l, n = 0) => layer.value === l && phase.value >= n
// phaseOf(l): the phase layer l shows, held at its end once the slide has gone past it. A part placed by
// phase alone moves back to its phase 0 place while its layer fades out on the next click.
const done = computed(() => Math.max(...layerAt.slice(0, step.value + 1)))
const phaseOf = (l) => (layer.value === l ? phase.value : done.value >= l ? last(l) : 0)
// Steps reached other than by one click forward (going back, loading a step): their count, passed to
// the slot as `jump`. A <StageText :jump="jump"> in a shown group shows its text at once after such a step.
const jump = ref(0)
watch(step, (now, old) => { if (now !== old + 1) jump.value++ })
const typed = computed(() => [0, phase.value][step.value] ?? props.cmd.length)
// Lines in the terminal: those of the calls that are done, then those of the one printing now.
const lines = computed(() => calls.flatMap((c, n) => c.out.filter((_, k) => step.value > printed[n] || (step.value === printed[n] && k <= phase.value)).map((text) => ({ text, late: text !== c.out[0] }))))
const ended = computed(() => step.value === end && phase.value === calls.at(-1).out.length - 1)

// A value waits hidden at the bottom, is the result there, moves up as the next input, then fades.
function place(v) {
  const k = layer.value
  const done = Math.max(...layerAt.slice(0, step.value + 1))
  // Back in the terminal: the last result fades where it is. Moved up, it would jump there while still visible.
  const before = layerAt[step.value - 1]
  if (!k && before && v.call === callAt[step.value - 1] && v.from === before) return 'ps-off'
  if (k && v.call === callAt[step.value]) {
    if (v.to === k) return 'ps-in'
    if (v.from === k) return lastSub(k) && phase.value === last(k) ? '' : 'ps-off'
  }
  return v.to <= (k || done + 1) ? 'ps-in ps-off' : 'ps-off'
}
</script>

<template>
  <Stepper :steps="end + 1" :captions="captions" :width="1760" :data-busy="busy ? '' : null">
    <div class="ps" :class="{ 'ps-quick': quick }">
      <div class="term big ps-term" :class="{ 'ps-off': layer }">
        <div class="term-bar"><i /><i /><i /></div>
        <pre class="term-body"><template v-for="(h, k) in history" :key="k"><div><span class="term-pr">$</span> {{ h.cmd }}</div><div>{{ h.out }}</div></template><div><span class="term-pr">$</span> {{ cmd.slice(0, typed) }}<span v-if="typed < cmd.length" class="caret" /></div><div v-for="(l, k) in lines" :key="'o' + k" class="ps-show" :class="{ 'ps-late': l.late }">{{ l.text }}</div><div v-if="ended" class="ps-show" :class="{ 'ps-late': phase }"><span class="term-pr">$</span> <span class="caret" /></div><div v-else-if="typed === cmd.length" :key="lines.length ? 'c1' : 'c0'" :class="{ 'ps-show': lines.length }"><span class="caret" /></div></pre>
      </div>

      <div class="ps-inside" :class="{ 'ps-off': !layer }">
        <div class="ps-index" :class="{ 'ps-calls': props.calls }"><div v-for="(n, k) in index" :key="k" :class="{ 'ps-cur': n.k === layer, 'ps-head': n.k < 0 }">{{ n.text }}</div></div>
        <div class="ps-stage">
          <div v-for="(v, n) in items" :key="n" class="ps-value" :class="place(v)">{{ v.text }}</div>
          <slot :layer="layer" :phase="phase" :at="at" :phase-of="phaseOf" :jump="jump" :sub="sub" />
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
.ps-calls { line-height: 62px; }
.ps-calls .ps-head { color: var(--ink); font-weight: 700; }
.ps-calls div:not(.ps-head) { padding-left: 28px; }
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
  .ps:not(.ps-quick) .ps-late { animation-delay: 0s; } /* its phase was the wait */
}
@media (prefers-reduced-motion: reduce) {
  .ps, .ps * { transition: none !important; }
}
@keyframes ps-show { from { opacity: 0; } }
</style>
