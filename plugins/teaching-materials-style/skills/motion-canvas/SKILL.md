---
name: motion-canvas
description: SeanYeh's house style and template for Motion Canvas animations: use when the point is something moving (a job travelling between machines, packets crossing hops, a schedule filling up; 動畫), as a standalone web page or embedded in a Slidev deck. Includes the project template, the deck component and the checker.
---

# Motion Canvas animations

For mechanisms where something moves and the motion is the point: a job travelling from login node to scheduler to compute nodes, a packet crossing hops, a schedule filling up over time. A diagram whose steps only add or highlight boxes stays a step-by-step SVG in the deck (the `slidev-decks` skill).

The same animation becomes two outputs: a standalone web page (published as an artifact) and an embed in a Slidev deck that advances with the deck's clicks.

## Template and scripts
Shipped with this skill:
- `templates/motion-canvas/`: Motion Canvas project with pinned versions. Start every new animation by copying it, keep `theme.ts` and `components/`, and write new scenes in `src/scenes/` (add them to `src/project.ts`). Read its README first: commands, files, URL parameters, pitfalls, and what the three example scenes show.
- `templates/slidev/MotionCanvas.vue`: the deck component.
- `scripts/check_motion.py`: plays every step and audits it.

## Look
- The Diagrams rules at the end of this file apply.
- Canvas 1920 x 1080, 60 fps, background `COLOR.page` (the deck's `--bg`), never white, so the animation sits on the slide with no visible frame. Text sizes from `FONT` in `theme.ts`, never under 24 px.
- The drawing fills the canvas: lay out boxes, rows and the timeline across the full 1920 x 1080 (margins about 60 px) instead of a small diagram in the middle. In a deck the frame takes the full width of the content area, so canvas pixels map almost 1 to 1 onto the slide.
- The one changed element of a contrast case uses `COLOR.accent` (text `COLOR.accentText`), which follows the viewer's accent; secondary text uses `COLOR.dim`.
- Every color, font size and machine dimension lives in `src/theme.ts`; scenes never hard-code a color or a size.
- A "Step x of y  Name" label in the bottom-right corner, updated each step.
- An explanatory caption line under the diagram may be Chinese. Draw it only when `SHOW_CAPTIONS` (the standalone page); in a deck the note column carries the explanation.

## Motion
- The opening, before the first step, draws the whole diagram (nodes fade in one after another, lines draw), so the first frame is never empty.
- Steps: use `step('name')` from `components/motion.tsx`, never `beginSlide()` directly. One idea per step.
- One `all()` per step, with `delay()` staggering the start of each action, never a chain of separate `yield*` lines that stop between actions.
- Movement, arrivals and appearing tokens use `travel()`, `flash()`, `popIn()` and `vanish()` from `motion.tsx`, never your own position or scale tweens, so a token never stops at a corner and every arrival ends with a flash on the target. Removed nodes are deleted from the scene.
- Durations stay short: a travel 0.6 to 1.8 s depending on distance, fades 0.2 to 0.3 s.
- A number that stands for a count or a value in the mechanism (a semaphore value, a counter, a time) changes at once to its next integer, with a flash on its box to mark the change; never tween it, which shows fractions such as -0.4237 that also overflow the box. Text bound to a numeric signal rounds it (`Math.round`) as a guard.

## Code pitfalls
- Follow the three pitfalls in the template README: `./project?project` in the player, `{...rest}` before `ref`, and `<Node>`, not `<>`, around each item of a `map()`.
- A local variable must not shadow an imported helper (a Txt named `step` hides `step()`).
- `npx tsc --noEmit -p .` must pass before building.

## Standalone page
- `npm run build`, then publish every file of `dist/` as the artifact, with `index.html` as the page. `?scene=name` plays one scene.

## In a Slidev deck
- Copy the built `dist/` to the deck's `public/motion/` (again after every rebuild) and `MotionCanvas.vue` to `components/`.
- `<MotionCanvas src="motion/index.html" scene="clusterFlow" :steps="7" />`, where steps is the number of `step()` calls in the scene (check_motion.py prints it). Give `at` an absolute click number to share clicks with the note column.
- Entering the slide must not change the picture: no blank frame, no load, no replayed opening. `MotionCanvas.vue` (an iframe in a page-level layer, loaded while its slide is still hidden, kept in a page-level map so a slide that Slidev re-creates takes the loaded frame over instead of loading it again, laid over the slide before the page change is drawn and sliding in with the content as its own view-transition group) and `embed.ts` (jumps straight to the step's end state) achieve this together; keep both parts when changing either.
- A click while a step is still playing finishes that step and plays the next one, so the animation never falls a step behind the slide's click count.
- The slide checker cannot see inside the canvas: run check_motion.py with `?embed=1` as well.

## Checks before publishing
- `python3 check_motion.py http://localhost:4174/ --scene name --shots shots/` for every scene, and once more with `?embed=1` when the animation goes in a deck. It must exit 0: no text outside the canvas or its box, overlapping or under 24 px, no step that never settles, no console error.
- Look at every step screenshot at full resolution, the opening and the final state included.
- For a deck, press through the slide with the arrow keys forward and back, enter it from the previous and from the following slide, and confirm the animation follows.
- Entry check for every animation slide, from the previous and the following slide: take screenshots about 16 ms and 500 ms after arriving; the two must be pixel-identical (forward entry shows the opening state, backward entry the final state). Any difference is the entry jump coming back. Also arrive the way a viewer does, from a few slides earlier with the arrow keys: the frame must load only once (count the requests for the player page), and a recording of the arrival must show no frame where the animation is missing. Then click twice quickly during a step: the player's step (`__motion.stage`) must still equal the slide's click count.
- The final step shows the finished result of the mechanism: compare its numbers (end time, completed jobs, safe sequence) with an independent calculation, so a scene never stops one step early.

<!-- shared:every-output -->
## Rules for every output

Throughout, "audience" means whoever reads or watches: students, reviewers, teammates, judges.

- Chinese wording follows https://github.com/LCY000/zh-tw-writing. Read its `SKILL.md` before writing, and run its `scripts/check_zh.py` on the finished text, fixing what it reports.
- Every figure (accuracy, counts, sizes) has a recorded source: where it came from, when, and under what conditions (test set version, sample count, per-class or overall). Do not state a condition the source does not show (for example "all measured on unseen data"); ask instead.
- Fill tables of results from the data files with a script (print every number from the JSON or CSV, then copy), not by retyping from memory or from another report.
- When results on one slide or table come from different versions of a method, program or rule set, say which version each comes from on that slide (title or note), for example "P and S2 under rules /4, S1 under /5".
- Commands, output and measured numbers shown in a document or slide come from an actual run, never invented: run the commands when possible, keep example output faithful to current versions, and keep the same object's IDs, sizes and names consistent everywhere it appears.
- Invented numbers that could be read as measurements (times, sizes, rates, counts with units) carry 示意 in the figure's caption row. Structure diagrams and plain labels such as block numbers do not.
<!-- /shared:every-output -->

<!-- shared:diagrams -->
## Diagrams (any tool)

Applies whether the diagram is drawn in Miro, generated with Python (matplotlib, graphviz, diagrams), written as SVG or Mermaid, or made in Figma, and whether it goes in a deck, a doc or a report. Pick the tool that fits the destination; the look stays the same.

### Boxes and colors
- Sharp-cornered boxes, border #1a1a1a width 2, text #1a1a1a (24 px at a 1920 px wide canvas, scale proportionally elsewhere).
- Outer container #aeacac, inner node container #e7e7e7, service boxes #adf0c7, bars and storage #6eea9e. In slides the deck's accent color may highlight one element per step.
- Nest containers to show what runs inside what.
- Size boxes so text fits on one line without crowding.

### Lines
- #333333, width 2, elbowed (orthogonal routing; in graphviz use splines=ortho).
- Mostly one-way arrows flowing top to bottom; network links may be two-way.
- Line labels horizontal, never vertical; same size as other line labels.
- No line passes behind any text. No crooked small jogs: align ends or make forks symmetric.

### Text
- English only, no Chinese.
- No special symbols (circled numbers, full-width parentheses, slashes).
- No side descriptions next to the diagram; short English line labels only.

### Layout
- Compact and symmetric. Minimize whitespace without losing content, leaving enough room for lines to route smoothly. Goal: diagrams that look bigger, cleaner and punchier.
- Export at a resolution that stays sharp on a 1920 x 1080 slide (SVG preferred; PNG at 2x).
- When drawing with code, derive every coordinate that must line up (an axis under a row of boxes, an arrow ending on a box edge, a label beside a line) from the same named constants as the shapes it touches, never from a second hand-typed number.
- Edges are never clipped: leave a margin around the canvas at least as wide as the thickest border (pad the SVG viewBox), so strokes on all four sides stay fully visible. Check by screenshotting the diagram alone at 2x.

---
<!-- /shared:diagrams -->
