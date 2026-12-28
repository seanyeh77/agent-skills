# Dg: order inside one click

All of it is optional. A `Dg` that uses none of it renders and animates as before. `Dg.vue` now needs `utils/phases.js` (already in the templates), and the transitions are in `styles/motion.css`.

| Feature | Where | Meaning |
|---|---|---|
| `draw` | prop of `Dg` | a line that appears is drawn along its path from its first point to its last, then the arrowhead appears. The point order is the direction. `dash` works; `arrow: 'both'` does not |
| `seq: n` | box, line, label | place in the step where it appears (`from`): 0 at once (default), 1 after everything with 0 has finished, and so on |
| `out: n` | box, line, label, mark | the same for the step in which it disappears (`until` + 1) |
| `t: { step: text }` | box, label | a text that is replaced changes one character at a time, and its box lights up for 0.4 s (not an `outer` box, not on the way back) |
| `id` | box | name for a mark |
| `marks` | prop of `Dg` | accent frames that move from box to box: `{ at, until, out, t }`, `t` is a short name in the corner |
| default slot `{ s, phase }` | `Dg` | shapes that are not boxes, drawn under the lines (circles in `DgRag.vue`) |

`at` of a mark: `{ step: id }`, or `{ step: { place: id, ... } }` when it moves later in the step or several times. Places are shared with `seq`. The mark appears at its first entry.

```vue
<Dg draw :w="1000" :h="96" :steps="3" :captions="[...]"
  :boxes="[
    { id: 'a', x: 0, y: 0, w: 200, h: 96, t: 'block 9' },
    { id: 'b', x: 400, y: 0, w: 200, h: 96, t: 'block 16' },
    { id: 'c', x: 800, y: 0, w: 200, h: 96, t: 'block 1' },
  ]"
  :lines="[
    { p: [[200, 48], [396, 48]], from: 2 },
    { p: [[600, 48], [796, 48]], from: 3 },
  ]"
  :marks="[{ at: { 1: 'a', 2: { 1: 'b' }, 3: { 1: 'c' } } }]"
/>
```

Rules
- Line first, then the mark (place 0 and 1). Never give a line and a mark the same place.
- One mark follows one thing. For another thing use a second mark, with `until` on the first, so that it fades and does not seem to move there.
- A mark moves in a straight line. Do not let it take a way the mechanism does not have (waiting to running, for example).
- With a mark, leave `hl` off the lines and boxes: one accent at a time. To follow the edges of a graph, draw accent lines (`hl`) over the plain ones instead of using a mark (`DgRag.vue`).
- Something that disappears and comes back needs two entries, one with `until` and one with `from`.

Time: a line takes 250 to 700 ms (1 ms per unit of length), a mark 500 ms, a fade 350 ms, plus 40 ms between places. Places start within 3150 ms (`usePhases`); longer lists start sooner than the previous place ends, so keep the sum below that: about four lines with their boxes.

Every position is a function of step and place. Going back, loading a step directly and `prefers-reduced-motion` show the end state; a click during play goes on with the next step. `data-busy` is set only while later places are still to come.
