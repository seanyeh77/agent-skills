# Process slides

`ProcessStage.vue` follows one real command: it is typed in the terminal, the slide goes inside the system, each click shows one layer (input at the top, what the layer works on, result at the bottom), the result moves up as the next input, and the terminal returns with the output. `utils/phases.js` plays the phases of each click. Both are in `templates/slidev/`; `new_deck.py` copies them. The worked example is `slides/components/FsInside.vue` in seanyeh77/os-slides. It belongs to that deck: read it, do not copy it.

| Picture (in this folder) | Step of the example |
|---|---|
| `process-slide-start.png` | command typed, the terminal waits |
| `process-slide-mid.png` | a layer half way: input at the top, the mark on the cell it found, no result yet |
| `process-slide-end.png` | output in the terminal |

## ProcessStage

| Prop | Content |
|---|---|
| `captions` | one per step, so the number of layers + 3: prompt, command typed, every layer, output |
| `history` | optional `[{ cmd, out }]` already in the terminal |
| `cmd`, `output` | the command and what it prints |
| `names` | index on the left; `names[0]` is where the command runs, `names[k]` is layer k |
| `values` | `values[0]` goes into layer 1, `values[k]` is the result of layer k |
| `phases` | number of phases of layer 1, 2, ...; the result appears in the last one |

The default slot gets `{ layer, phase }`: `layer` is 0 outside the layers. It is drawn on a stage of 1280 x 620 px; keep the drawing between y = 100 and y = 440, because the input and the result use the rest. Set `clicks` in the frontmatter to the number of layers + 2.

Parts for the slot, all placed by the slide with `left`, `top`, `width`: `ps-work` (all parts of one layer), `ps-cell` (`ps-found` for the one that was found), `ps-mark` (frame around a cell; move it with `transform: translate()`), `ps-arrow` with `ps-right` or `ps-down`, `ps-note` (`ps-ink` for dark text). Add `ps-off` to hide a part; never use `v-if` for this, it cannot fade.

One layer of three phases, the mark going from the first cell to the second, then the arrow and the result:

```vue
<ProcessStage v-slot="{ layer, phase }" :captions="captions" :cmd="CMD" :output="OUTPUT" :names="NAMES" :values="VALUES" :phases="[3]">
  <div class="ps-work" :class="{ 'ps-off': layer !== 1 }">
    <div v-for="(f, n) in FILES" :key="f" class="ps-cell" :style="{ left: 0, top: 100 + n * 96 + 'px', width: '400px' }">{{ f }}</div>
    <div class="ps-mark" :class="{ 'ps-off': phase < 1 }" :style="{ width: '400px', transform: `translate(0, ${phase < 2 ? 100 : 196}px)` }" />
    <div class="ps-arrow ps-right" :class="{ 'ps-off': phase < 3 }" style="left: 412px; top: 243px; width: 148px" />
  </div>
</ProcessStage>
```

## Time

- `ProcessStage`: `TYPE` 15 ms per character, `FIRST` 1050 ms before phase 1 (the value moves up, then the layer fades in), `NEXT` 420 ms before every later phase.
- `usePhases`: phases start within 3150 ms, longer lists are sped up, so a click plays 3.5 s at most with the last fade. Six phases fill it exactly; use no more.

## usePhases, for a slide with another frame

`const { phase, busy, quick } = usePhases(step, times)`: `step` is a ref from `useClicks`, `times(step)` returns the wait in ms before each phase (`[]` plays nothing). Bind `:data-busy="busy ? '' : null"` on the root. One click forward plays; the next click cancels it and plays the next step. Going back, loading directly, leaving the slide and reduced motion jump to the end state. `quick` is true after a jump: switch off delays and movement.

## Write a new process slide

1. Run the real command. Keep its output, the date and the machine in a comment and in the NOTES. No real run, no process slide.
2. List what the real system does, step by step, its checks and what happens when they fail included, and test a failure. Only then choose the layers: what each receives, which structure it looks at, what it hands on. One result must be the next input, word for word. A check that can stop the process is a layer of its own or is named in a caption. This fills the four process columns of the OUTLINE.
3. Make a component that fills the props of `ProcessStage` and draws one `ps-work` per layer. Every part is a function of `layer` and `phase`, nothing else. One thing moves at a time.
4. Classes for this slide only get their own prefix (`fsi-` in `FsInside.vue`). Never name a variable `$clicks`.
5. Look at every step at its end state, once in mid-play, and after going back two steps.
