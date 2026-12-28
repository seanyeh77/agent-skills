<script setup>
import { onMounted, onUnmounted, ref, watch } from 'vue'
import { useIsSlideActive } from '@slidev/client'
import { useClicks } from '../utils/clicks.js'
import '../utils/copy.js'
import { esc, hlShell } from '../utils/hl.js'

// cmds: [{ c: 'command', o: 'output html' }]. Each click types the next command.
// keep: how many finished commands stay above the one being typed.
// big: 40 px instead of 29 px, only for a terminal that fills the slide.
// all: show every command at once, no typing (for checkpoint slides).
// dir: working directory shown in the title bar. A command may set its own
// dir (where it runs) and to (where it leaves you, for cd).
const props = defineProps({
  cmds: { type: Array, required: true },
  keep: { type: Number, default: 2 },
  prompt: { type: String, default: '$ ' },
  start: { type: Number, default: 0 },
  all: Boolean,
  big: Boolean,
  dir: { type: String, default: '' },
})
const clk = useClicks('term:' + props.start + props.cmds.map((x) => x.c).join('|'))
const active = useIsSlideActive()
const html = ref('')
const title = ref('')
// Directory at step i: the latest dir or to set at or before command i.
function dirAt(i, done) {
  let d = props.dir
  for (let k = 0; k <= i && k < props.cmds.length; k++) {
    const x = props.cmds[k]
    if (x.dir) d = x.dir
    if (x.to && (k < i || done)) d = x.to
  }
  return d
}
let run = 0
const reduced = typeof window !== 'undefined' && matchMedia('(prefers-reduced-motion: reduce)').matches
const wait = (ms) => new Promise((r) => setTimeout(r, reduced ? 0 : ms))
// Each command may carry its own prompt (p), e.g. inside a container.
const pOf = (i) => props.cmds[i]?.p ?? props.prompt
const pAfter = (i) => props.cmds[i]?.after ?? (props.cmds[i + 1] ? pOf(i + 1) : pOf(i))
const pr = (p) => `<span class="term-pr">${esc(p)}</span>`
// Finished command lines have the copy button of the code blocks (utils/copy.js), for students following along.
const copyBtn = (c) => `<button type="button" tabindex="-1" class="slidev-code-copy" data-copy="${esc(c).replace(/"/g, '&quot;')}" aria-label="Copy"></button>`
const line = (x, i) => `<span class="cl">${pr(pOf(i))}${hlShell(x.c)[0]}${copyBtn(x.c)}</span>${x.o ? `<span class="out">${x.o}</span>\n` : ''}`

async function show(step, animate) {
  const id = ++run
  const nn = step + props.start
  title.value = props.all ? dirAt(props.cmds.length - 1, true) : nn === 0 ? dirAt(0, false) : dirAt(Math.min(nn, props.cmds.length) - 1, !animate)
  if (props.all) {
    html.value = props.cmds.map(line).join('') + pr(pAfter(props.cmds.length - 1))
    return
  }
  const n = step + props.start
  const from = Math.max(0, n - props.keep)
  const before = props.cmds.slice(from, Math.max(0, n - 1)).map((x, k) => line(x, from + k)).join('')
  if (n === 0) { html.value = pr(pOf(0)); return }
  const i = Math.min(n, props.cmds.length) - 1
  const cur = props.cmds[i]
  if (!animate) { html.value = before + line(cur, i) + pr(pAfter(i)); return }
  // 15 ms per character, but long commands finish within about 0.8 s.
  const len = cur.c.length
  const stepChars = Math.max(1, Math.ceil(len / 55))
  for (let k = 0; k <= len + stepChars - 1; k += stepChars) {
    if (id !== run) return
    html.value = before + pr(pOf(i)) + (hlShell(cur.c.slice(0, Math.min(k, len)))[0] || '')
    await wait(15)
  }
  await wait(150)
  if (id !== run) return
  html.value = before + line(cur, i) + pr(pAfter(i))
  title.value = dirAt(i, true)
}

// Fit the longest line of any step into the box: shrink the font instead of
// letting text run past the frame. Geist Mono advances 0.6em per character.
const root = ref(null)
const size = ref(props.big ? 40 : 29)
const plain = (s) => s.replace(/<[^>]*>/g, '').replace(/&[a-z]+;/g, 'x')
const longest = () => Math.max(
  ...props.cmds.map((x, i) => pOf(i).length + x.c.length + 2),
  ...props.cmds.flatMap((x) => (x.o ? plain(x.o).split('\n').map((l) => l.length) : [0])),
)
function fit() {
  const el = root.value
  if (!el) return
  const pad = props.big ? 84 : 68
  const base = props.big ? 40 : 29
  size.value = Math.min(base, Math.floor(((el.clientWidth - pad) / (longest() * 0.62)) * 10) / 10)
}
let ro = null
onMounted(() => {
  show(clk.value, false)
  fit()
  ro = new ResizeObserver(fit)
  ro.observe(root.value)
})
onUnmounted(() => ro?.disconnect())
watch(clk, (n, o) => show(n, active.value && n === o + 1))
</script>

<template>
  <div ref="root" class="term" :class="{ big }">
    <div class="term-bar"><i /><i /><i /><span v-if="title" class="term-dir">{{ title }}</span></div>
    <pre class="term-body" :style="{ fontSize: size + 'px' }"><span v-html="html" /><span class="caret" /></pre>
  </div>
</template>
