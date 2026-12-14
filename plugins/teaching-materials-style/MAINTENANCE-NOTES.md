# Maintenance notes: teaching-materials-style

For whoever edits the skills of this plugin (`slidev-decks`, `pptx-decks`, `motion-canvas`, and `teaching-materials-style` for documents and diagrams; one skill until 1.17.0). Nothing here is needed to make a deck, so no `SKILL.md` points to this file. It holds the reasons and history that used to stand between the rules: read the matching entry before changing or removing a rule.

## Order and length (1.20.0)

- **Why this order.** After a conversation is compacted only the first 5,000 tokens or so of a skill stay. Rules that need judgement come first; values and what a script checks come last. `late()` in `scripts/check.sh` enforces it, with a list of traps that must stay in the first part.
- **Rules with two copies.** `useClicks`, fake bold and the PowerPoint XML traps stand in `SKILL.md` as one line and in `references/` in full: no script finds them, and references are often not read.
- **Scripts name the references** at the step where they apply, as a separate line, never inside `next_steps()` (at most 5 lines) and never after the count.
- **Comparison.** One brief, three decks: the old skill cut at 5,000 tokens, the new one cut, the new one in full. All ended with 0 problems after 12 to 14 minutes and looked alike. Both agents with a cut text read the rest again, so this shows no loss, not a gain. The small text found on the first run came mostly from docker-workshop components (NOTE label 20 px, file tag 17 px).

## Slidev decks

- **Light backgrounds only.** Dark styles such as terminal or blueprint were tried and rejected.
- **Palette.** The "teaching" preset is the hybrid option: neutrals and fonts come from the design system; the accent (teal by default), sharp corners and thin borders stay from the earlier slide style.
- **Default accent #027874.** The earlier #0e827d reaches only about 3.9:1 on accent-soft (#e1efee); text needs 4.5:1.
- **Accent picker.** The choice is stored under `ui-accent`, so every page on the same site shares it, the design system's docs included. Old components must be migrated too: a picker that recolors the progress bar but leaves the diagrams teal is worse than no picker.
- **Page transitions.** Fading the new page over the old one shows two copies of every title and table for a moment, which viewers read as the slide stuttering. Hence the View Transitions API with one layer per part; the template's comments describe each part.
- **`useClicks(key)`.** After a view-transition page change, the first click makes Slidev swap the slideshow container (div to TransitionGroup), which re-creates every slide. The new component receives the new count in the same frame, before the old state is drawn, so every CSS transition on that first click jumps. `useClicks` follows the count only after the component has been drawn (two animation frames after mount). `$clicks` is a name Slidev injects into every component, so a variable with that name breaks the build.
- **Content before look.** One slide went through ten versions (range bars, big numbers, tags, tinted strips, an axis chart, a table, a numbered list), all rejected; what fixed it was content and order.
- **At most three text sizes.** Five sizes on one slide read as noise.
- **Axis and depth asked before outlining a report.** It avoids rebuilding the deck around a different axis later.
- **Share of animated slides.** Until 1.16.1 animated slides had to be the majority, and the scripts failed otherwise. Since 1.17.0 the question is whether steps make the content easier to understand; the scripts only print the share.
- **Motion rules (1.23.0).** In a set of 14 decks, 204 clicks changed the picture with no intermediate state, so slides switched like frames. The cause was in the shared components and in OUTLINE rows that only said "appears". Hence `styles/motion.css`, the click components in `templates/slidev/`, and the 變化 column. The user rejected 3D scenes, a moving camera, boxes on boxes and a terminal with a dense table beside it; the approved form is `references/process-slide.md`. Two directions as still pictures settled in one round what four finished samples had not.
- **Column 檢查與失敗.** A finished slide showed `open()` without its permission check. Every check looked at the picture, none at the content, and the user found it. No script can tell whether a step is missing, so the OUTLINE asks for it, also for figures whose title says 流程, 過程 or 步驟.
- **Templates of the click components** are the same files as in seanyeh77/os-slides (commit 327e2e5). Change both together; `cmp` shows a difference. `Dg` draws lines in order and moves marks (`references/dg-motion.md`); its worked examples are Linked Allocation and the process states in that repo. Only what moves is copied, not the theme. `FsInside.vue` is the worked example and stays in that deck.
- **Source of the theme.** `slides/styles/index.css` of os-slides has one minified line of about 107 KB: the built CSS of another deck, UnoCSS utilities included. Most of it has a readable source in `slides/styles/` (`tokens.css`, generated from ui-design-system, `textbook.css`, `index.css`) of seanyeh77/cluster-slurm-slides, a relative of docker-workshop: 220 of the 224 class names there are in that line. The rules for `.sd svg`, `.rt` and `.gantt-info` have no readable source in the repositories searched. The fixes to compare, focus and the tables were not sent back to a source; `styles/motion.css` overrides the theme instead.
- **Older OUTLINE files.** The 變化 column and the process columns are required only when the table header has 變化. `new_deck.py` has written it since 1.23.0, so finished decks are checked as before.

## Checkers

- `check_slides.py` strips the zero-width characters that KaTeX's text contains before measuring, so a formula is not reported as wrapped or empty. `setup/katex.ts` turns the hidden MathML copy off, because the checker would report it as clipped text.
- Colors are read by painting them on a canvas (`COLOR_JS`), never by matching the string. Until 1.18.1 every color whose blue is 0 (black, red, olive) counted as transparent and its text was not checked, and `color-mix()` or `oklch()` colors slipped past the table and theme checks.
- Symbols are allowed in code and terminal output, which is shown as it is: `docker compose up` really prints a check mark.
- `check_slides.py` and `new_deck.py --check` each read the OUTLINE on their own, because the checker is also downloaded as a single file. `tests/test_check_slides.py` runs both on the same tables; change them together. The six words of the 變化 column stand in both scripts (`CHANGES`); a test compares them. `tests/test_new_deck.py` covers what `new_deck.py` creates and the process columns.
- New checks in 1.19.0 were tried on thirteen published decks (docker-workshop, cluster-slurm, ibtrace-overhead). A check fails a deck only when it had no false report there; the others warn. Do the same for the next one, with the default wait: at `--settle 450` fades and typed terminals are not finished and the reports are wrong.
- Contrast leaves out code: github-light tokens on the highlight band reach only 3.0 to 4.2:1, which the user accepted. A parent whose box does not lie behind the text is not its background (a tick label placed below its bar was reported by mistake).
- Corners up to 4 px on inline code are allowed: the user picked this from three rendered versions (all square, inline code only, all rounded), and 11 of the 13 decks already had it.
- Only titles with a question mark count as questions; 「為什麼…」 without one is accepted. 「同一組」 and 「重點」 are not checked, because most uses are right.
- The number of text sizes per slide is not checked: depending on what counts, 17 to 120 of 156 accepted slides would have been reported.
- **Motion checks (`snap`, `shift`, `overlap`).** Fourteen decks passed every older check while 204 clicks on 80 slides changed the picture with no motion at all: the checker only looked at end states. `MOTION_JS` compares each slide before and after a click and asks `getAnimations()` and the `transitionend` events how long each change took. Screenshots or samples alone are not enough: on a busy machine a whole transition can fall between two frames. Samples are used only for changes a script drives.
- **Limits of `snap`.** 150 ms for a change, 120 ms for something that leaves: 100 ms looks like a switch, and the user approved a slide whose old value leaves in 120 ms while the next one moves into its place. Words that replace other words (captions, "Step 2 of 5"), terminal output, canvas and iframe are not reported.
- **What `shift` measures.** Glyphs, not boxes: a highlighted code line gets 32 px wider while its text stays. Text that turns bold keeps its edge or its center. An element that animates its own position moves on purpose; one that is pushed by a neighbour does not, even when it is pushed slowly.
- **`overlap`** needs a fill on both boxes: a frame without a fill is the usual marker around a cell.
- **`dense`** counts the visible characters of a step-by-step figure. For the same content the user rejected a figure with up to 662 and picked one with at most 253; 450 lies between. Only two samples, so it warns.
- **`data-busy`.** A component that plays in timed phases sets it on its root while it plays. Between two phases nothing runs and nothing changes for up to a second, so without it the checker looks in the middle of the playback.
- The count must stay the last line: the CI of existing decks reads it with `tail -1`.
- `--expect` exists because screenshots from a stale build once showed text that had already been fixed.
- Address of the checker for a machine without the skill: https://raw.githubusercontent.com/seanyeh77/agent-skills/main/plugins/teaching-materials-style/skills/slidev-decks/scripts/check_slides.py
- Address of the skills with their templates: https://github.com/seanyeh77/agent-skills/tree/main/plugins/teaching-materials-style/skills

## Motion Canvas

- **Entering a slide must not change the picture.** Slidev keeps the neighbouring slides mounted but hidden (`display: none`), where Motion Canvas would measure every box and text as size 0 and keep it, so the iframe cannot simply sit inside the slide. `MotionCanvas.vue` teleports it to a page-level layer: it loads while its slide is still a hidden neighbour, parked inside the window with opacity 0 behind the deck (Chrome throttles an iframe moved off-screen, which freezes it mid-step), and on arrival it is laid over the slide's placeholder box, whose position a requestAnimationFrame loop copies. `embed.ts` answers the first `motion:goto` by jumping to that step's end state without playing the opening or earlier steps; the final state is reached by fast-forwarding the last segment. If the animation has not reported back after 6 s, the iframe is reloaded.
- **Fonts.** The player page loads its Google Fonts stylesheet without blocking (`media="print"` swapped on load) and waits at most 2.5 s for Inter. A blocking stylesheet keeps the player script from running, so on a slow phone connection the frame stays white.

## PowerPoint

- **`check_pptx.py` (1.21.0)** was tried on 78 readable files of Apache POI's test data, 14 of them with animations made in PowerPoint: no crash, and one false report, since fixed: pictures and groups carry no `grpId`, also in files PowerPoint saved. No deck made with this skill was at hand, so Morph, Section Zoom and the motion-path rules are tested on made-up XML only.
- Speaker notes are only a warning: the user's own competition deck of 2026 holds its script there.

- **Readable screenshots.** Measured in one deck: two full-width panels side by side landed at 4 pt and a whole floor plan at 8 pt; a full-window overview lands near 5 pt.
- **Courier New for code.** A font missing on the presenting machine is substituted with different widths, and symbols such as `{id}` run together.
- **Entrance effects only.** Nothing disappears again, so the last click shows the complete slide, and so does the PDF export, which shows the final state.
- **No step longer than 1 s.** A longer path drags, most visibly on a short arrow: a token crossing 1 in in 1.5 s reads as stuck.
- **Section Zoom, not Summary Zoom.** Two attempts failed. PowerPoint's Summary Zoom (`psuz`, one frame with all tiles, `psuz:gridLayout`) is re-laid out by PowerPoint into a centred cluster with a fixed 0.148 in gap, hiding any text placed beside the tiles. The same structure without `gridLayout` made the file need repair.
