# Process slides

`ProcessStage.vue` follows one real command: it is typed in the terminal, the slide goes inside the system, each click shows one layer, or one action of it (input at the top, what the layer works on, result at the bottom), the result moves up as the next input, and the terminal returns with the output. `utils/phases.js` plays the phases of each click. Both are in `templates/slidev/`; `new_deck.py` copies them. The worked example is `slides/components/FsInside.vue` in seanyeh77/os-slides. It belongs to that deck: read it, do not copy it. `OpenRead.vue` in the same folder is the example of a command that makes two calls.

| Picture (in this folder) | Step of the example |
|---|---|
| `process-slide-start.png` | command typed, the terminal waits |
| `process-slide-mid.png` | a layer half way: input at the top, the mark on the cell it found, no result yet |
| `process-slide-end.png` | output in the terminal |

## ProcessStage

| Prop | Content |
|---|---|
| `captions` | one per step, so the number of layer clicks + 3: prompt, command typed, every click of every layer, output |
| `history` | optional `[{ cmd, out }]` already in the terminal |
| `cmd`, `output` | the command and what it prints; leave `output` out with `calls` |
| `calls` | optional, for a command that makes several calls: see below |
| `names` | index on the left; `names[0]` is where the command runs, `names[k]` is layer k |
| `values` | `values[0]` goes into layer 1, `values[k]` is the result of layer k |
| `phases` | number of phases of layer 1, 2, ...; the result appears in the last one. An array (`[1, 2, 2]`) gives that layer one click per entry, each with that many phases, the result in its last click |

With `calls` the terminal comes back after every call. Each item is `{ name, layers, input, out }`:

- `name`: heading in the index, above the layers of this call. `names[0]` is then not shown.
- `layers`: number of layers of this call. Layers are numbered through all calls, so `names[k]`, `values[k]`, `phases[k - 1]` and `layer` in the slot keep counting in the second call.
- `input`: what the first layer of this call receives. `values[0]` is not used; `values[k]` is still the result of layer k. The last result of a call does not move up, the next call starts with its own `input`.
- `out`: the lines the terminal shows after this call, below the earlier ones. They appear one by one; the prompt returns after the last call. At most four lines, or they are sped up.

`captions` then has one entry per step: prompt, command typed, and for every call its layers and one terminal step. `clicks` is the number of layer clicks + the number of calls + 1. A failing call fits in the last `out`, next to the one that worked. Nine lines fit in the terminal only with a smaller line height, set by the slide under its own class.

The default slot gets `{ layer, phase, at, phaseOf, sub }`: `layer` is 0 outside the layers, `sub` is the click within a layer of several clicks (0 otherwise). A part asks `at(l, n)` (layer l, from phase n on), never `phase < n` alone: a part of another layer would stay on under its hidden `ps-work` and flash when that layer comes back. A part placed by phase uses `phaseOf(l)`, which holds a layer's last phase once the slide is past it, so the part does not slide back while its layer fades out. `check_slides.py` reports both (`ghost`, `drift`). It is drawn on a stage of 1280 x 620 px; keep the drawing between y = 100 and y = 440, because the input and the result use the rest. Without `calls`, set `clicks` in the frontmatter to the number of layer clicks + 2 (a layer counts one click per entry of its array).

Parts for the slot, all placed by the slide with `left`, `top`, `width`: `ps-work` (all parts of one layer), `ps-cell` (`ps-found` for the one that was found), `ps-mark` (frame around a cell; move it with `transform: translate()`), `ps-arrow` with `ps-right` or `ps-down`, `ps-note` (`ps-ink` for dark text). Add `ps-off` to hide a part; never use `v-if` for this, it cannot fade.

One layer of three phases, the mark going from the first cell to the second, then the arrow and the result:

```vue
<ProcessStage v-slot="{ layer, at, phaseOf }" :captions="captions" :cmd="CMD" :output="OUTPUT" :names="NAMES" :values="VALUES" :phases="[3]">
  <div class="ps-work" :class="{ 'ps-off': layer !== 1 }">
    <div v-for="(f, n) in FILES" :key="f" class="ps-cell" :style="{ left: 0, top: 100 + n * 96 + 'px', width: '400px' }">{{ f }}</div>
    <div class="ps-mark" :class="{ 'ps-off': !at(1, 1) }" :style="{ width: '400px', transform: `translate(0, ${phaseOf(1) < 2 ? 100 : 196}px)` }" />
    <div class="ps-arrow ps-right" :class="{ 'ps-off': !at(1, 3) }" style="left: 412px; top: 243px; width: 148px" />
  </div>
</ProcessStage>
```

## Time

- `ProcessStage`: `TYPE` 15 ms per character, `FIRST` 1050 ms before phase 1 (the value moves up, then the layer fades in), `NEXT` 420 ms before every later phase, `LINE` 900 ms before every later line of `out`.
- `usePhases`: phases start within 3150 ms, longer lists are sped up, so a click plays 3.5 s at most with the last fade. Six phases fill it exactly; use no more.

## usePhases, for a slide with another frame

`const { phase, busy, quick } = usePhases(step, times)`: `step` is a ref from `useClicks`, `times(step)` returns the wait in ms before each phase (`[]` plays nothing). Bind `:data-busy="busy ? '' : null"` on the root. One click forward plays; the next click cancels it and plays the next step. Going back, loading directly, leaving the slide and reduced motion jump to the end state. `quick` is true after a jump: switch off delays and movement.

## Write a new process slide

1. Run the real command. Keep its output, the date and the machine in a comment and in the NOTES. No real run, no process slide.
2. Get the ledger (below), so that the steps, checks and failures of the real system are known before the picture. Test a failure. Only then choose the layers: what each receives, which structure it looks at, what it hands on. One result must be the next input, word for word. A check that can stop the process is a layer of its own or is named in a caption. This fills the three process columns of the OUTLINE.
3. Make a component that fills the props of `ProcessStage` and draws one `ps-work` per layer. Every part is a function of `layer`, `sub` and `phase`, nothing else. One thing moves at a time. A layer that does several actions the audience must follow (a number converted in several moves) gets one click per action through an array in `phases`, not a slide of its own.
4. Classes for this slide only get their own prefix (`fsi-` in `FsInside.vue`, `opr-` in `OpenRead.vue`). Never name a variable `$clicks`.
5. Look at every step at its end state, once in mid-play, and after going back two steps.

## The ledger: FACTS-<deck>.json

What a correct slide must contain, written by an agent that has not seen the slide, its OUTLINE row or the NOTES: the author leaves out what the author does not think of. `new_deck.py --check` asks for it when the OUTLINE has process slides (a figure whose title names a process or whose change moves, or a row of the section 過程頁). `check_facts.py <slides_dir> <deck>` compares it with the slides and NOTES without a browser; its first lines give the form of the file.

Prompt for a fresh agent, with nothing else from the conversation:

```text
Deck: <title>. Audience: <who, what they know>. You have not seen the slides; do not open any file of the deck.
For each slide title below, list what a correct slide about it must contain: the steps, what the system checks,
and what happens when a check fails. 5 to 9 items per slide, from how the real system works.
Write FACTS-<deck>.json: {"slides": [{"n", "title", "items": [{"say", "kind": "step|check|failure", "must", "any"}]}]}.
must: false only for a detail the slide may leave out, with "reason". any: 3 to 8 strings, Chinese and English, one of
which a slide that says this would contain. Specific ones: not a word of the title or of the deck's subject.
Slides: <n. title, one per line>
```

When the comparison reports an item, change the slide. Three other answers are allowed: add a string that means the same, when the slide does say it; `must: false` with the reason, when the item is wrong or belongs to another slide; correct the title or number after slides moved. Show the user the `must: false` items once. Never rewrite the ledger from the slide.
