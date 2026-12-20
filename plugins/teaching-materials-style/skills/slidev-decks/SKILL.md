---
name: slidev-decks
description: SeanYeh's house style for Slidev slide decks: use for any talk, lecture, workshop, report or proposal deck (簡報、投影片) unless a .pptx is asked for, and to change, review, check or publish an existing Slidev deck. Covers planning, layout, animation, the deck scaffold and the slide checker.
---

# Slidev decks (Textbook theme)

For any deck: lectures and workshops, talks, project and competition reports, proposals. The order is: BRIEF, OUTLINE, approval, build, checker, publish.

- **Start** every new deck with `uv run --no-project python scripts/new_deck.py <slides_dir> <name> --title '...'`. It writes the headmatter, the BRIEF, OUTLINE and NOTES files and any missing wiring and click components. The user fills the BRIEF and approves the OUTLINE (checked with `--check OUTLINE-<name>.md`) before any slide is built.
- **Finish** with the checker on the built deck. A deck is not finished while it exits with 1:
  `npx slidev build --base ./ && npx vite preview --outDir dist --port 4173 &` then `python3 scripts/check_slides.py http://localhost:4173/ --outline OUTLINE-<deck>.md --shots shots/` (needs Playwright and a Chromium), and `check_facts.py`.
- Read the matching file in `references/` before that work; the two scripts also name the ones that apply:

| Before | Read |
|---|---|
| updating an older deck, reusing older components, or changing page transitions, accent picker or design tokens | `wiring.md` |
| a slide that follows a process | `process-slide.md`; no real run: `dg-motion.md` |
| drawing measured results | `data-animation.md` |
| building a deck with terminal commands the audience will type | `command-page.md` |
| working in a repo with several decks (shared styles included), deploying, or publishing as an artifact | `publish.md` |
| planning topics; testing the finished deck on a reader | `reading-test.md` |
| making a deck in the ui-design-system look | `ui-variant.md`, `wiring.md` |

- Late in a long conversation only the first part of this file is still in view. When you cannot see its last section, Diagrams, read this file again before building or publishing.
- The theme is `slides/styles/index.css` of github.com/seanyeh77/os-slides: the click components need its rules. Copy it and the other layouts from there. These rules win over older styles.

<!-- shared:step-by-step -->
## Step by step, or complete from the start (Slidev and PowerPoint)

For every slide, first ask whether its content can be broken down step by step.
- It can, and the steps make it easier to understand: reveal it step by step. A conclusion, the takeaway line included, appears after the evidence it rests on. The slide still never starts nearly empty: the title and the first part or frame (the outer container, the given columns, the axis) are there when it appears, which is also what the audience sees if animations do not play.
- It cannot, or steps do not help: the slide is complete from the start, conclusion included, and the reason is written down (Slidev: the animation column of the OUTLINE; PowerPoint: the deck's outline or generator script), drawn from that slide's content ("the example is only three product names", "seven levels on one speed axis must be seen together"), never from its layout alone ("definition slide").
- The share of animated slides follows from these answers; there is no minimum.
<!-- /shared:step-by-step -->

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

<!-- shared:titles -->
## Titles and wording
- Titles are top-left by default, with the content centered in the remaining space (on some slides the title sits right above the content); never centered, concise and formal, never colloquial, never questions. Section dividers are centered horizontally: large section number in the accent color, subsections on the right. Jokes and analogies go in the body, dialogue boxes or the script file.
- All on-slide text (item titles, body, note column, takeaways, tables) uses formal written wording, not vivid colloquial phrases ("版本衝突", not "版本會打架").
- Every symbol and legend entry is explained on the same slide, in one short line (note column, caption, or beside the figure): ▲ ▼ =, arrows, colours, units, icons, code letters. The script, an earlier slide or the presenter's voice do not count.
- Terms and abbreviations are defined once, at first use (a note on that slide, or a definition slide), and not at all when the audience already knows them (their own product, standard words of their field such as EMS or PUE for a data-centre audience).
- Prefer a self-explanatory name over a code letter: "Suggest only" and "Original control", not "B" and "A". A letter that is kept is explained on the same slide.
- An English label in a diagram gets a Chinese gloss only when the deck has not defined it yet and the audience would not know it, in the caption of the step that first uses it. No separate gloss line under the figure.
- Check: list every symbol, term and abbreviation with the line or slide that explains it, then remove definitions the audience does not need.
<!-- /shared:titles -->

## OUTLINE
- Tasks before slides: per topic, what the audience can do afterwards and what they must see together to do it: that is one slide. Cover test per row: can its question be answered with every other slide hidden?
- It decides each slide's animation and is never skipped: not when the user wants everything built without review (write it and continue without waiting), not when slides are added to or changed in an older deck (write it from the existing slides first).
- Usually static: cover, objectives, section, end, summary grid, one-sentence statements. Usually animated: definitions (example after the meaning), tables (rows revealed, given columns visible), figures (built in the order things happen).
- A second pass merges steps where several clicks add nothing: rows of one kind that are read at a glance, one formula with other numbers (the first row alone, the rest together), or more than six steps of one kind (one click per meaningful group). Steps stay separate when their order is the point, or each is a different concept, a question the audience answers first, or one action of a mechanism.
- For a project, research or evaluation report, first get the main axis (method or results) and the depth from the user (section 7 of the BRIEF). Default for a technical report to seniors or reviewers: method details, one real worked example and an evidence table, results last.

## Content first
Design the argument before the look.
- Before any layout, write down the question the audience has when the slide appears and the one or two things they must leave with. The rest is supporting detail: setup conditions in one small muted line at the bottom or in the script, secondary evidence in the script under 被問到時.
- Pair each piece of evidence with the conclusion it supports, in the order evidence, meaning, conclusion; never all evidence first and all conclusions after. The meaning is the step usually missing before 「所以」: one short sentence on what the number means. Test: cover the conclusion; a reader should be able to guess it from the lines above.
- Show the items, not only a range: 「快 3.4–60.0 %」 hides which programs gained. With per-item values, draw one row per item on a shared baseline.
- Two parts of one slide (two findings, a claim and its evidence) are stacked top to bottom in one column, never left and right halves or side-by-side cards. Several cards, pain points or steps never sit in a horizontal row: use the `focus` layout, index on the left, the current item large on the right. Two views of one thing (a graph and its program) do stand side by side on one slide, and each click marks the same part in both.
- No tinted or highlighted blocks for emphasis (a colored strip, a soft-fill box, a marker-pen highlight). Use order, size and weight; separate groups with whitespace or a 1.5 px rule.
- Describe a tool from its source at the release tag the results came from, and name the tag on the slide or in the script. For each input of a rule, say who supplies it (measured by the tool, given by the user, a fixed constant).
- Every computed number shows its formula on the figure, in the step it first appears (not only in a caption or script). A formula gets one worked example before its general form, invented inputs marked 示意, every value from a script.
- When the user calls a slide bad, show two to four versions that differ in structure or reasoning, not decoration, as stills on one page, and push nothing until the user picks.

## Slides
- Light backgrounds only, canvas 1920 x 1080. One concept per slide: title plus one component (two for two views of one thing). Per-click explanations go in the right-side note column (330 px, accent left border, NOTE label), only the key point of that step, usually "command or option: what it does"; leave a step empty when the screen already says it, which hides the column. Anything the audience must do appears on the slide itself.
- No Slidev speaker notes (`<!-- -->`). Longer explanations and the talk script go in `NOTES-<deck>.md`, one section per slide. After inserting, deleting or moving slides, renumber its headings and every 「第 N 張」.
- Every slide stands on its own, quizzes, statements and takeaways included: the data, numbers, symbols and names needed to read it are on it, never 「上例」 or 「前面的表」. A worked example keeps its data and its working on one slide, given columns visible and results revealed per click; a follow-up variant repeats the full table with the changed value. Only a term's definition may stay on the slide that first used it.
- Layouts: cover; section divider; objectives or agenda; focus; statement; definition (term left, meaning and example right); compare table; quiz; figure with a one-line takeaway in the accent color; reference table; Bento grid for summaries; end slide naming the next topic.
- Turn a rule that would be a paragraph into something visible, in this order: a step-by-step diagram; a real example or output first, the rule as its takeaway; short sentences one per click (focus layout); a condition-and-result table; before/after diff; a quiz whose explanation is the rule. Only when none fits, a statement: the conclusion as a one-line heading, at most one short muted sentence below it, left-aligned and vertically centered.
- Headings and labels never wrap: shorten them or widen the column. "Not yet" and "not chosen" use the muted ink color, never opacity.
- Compare tables: name the first column (項目, 情況); two equal cells become one cell across both columns.
- Bold text needs a family that has the weight (Noto Sans TC 400 to 700); a one-weight face such as 芫荽 Iansui gets a fake bold. Colors, radii and fonts come from the design-system tokens, never hard-coded.
- Formulas use KaTeX, also the ones the checker only warns about (plain prose excepted) (`$…$`; in an SVG, a `foreignObject` with `tex('…$x$…')` from `utils/tex.js`), at the body size and in the ink and accent tokens. Name quantities with short words, `\text{waiting} = \text{cycles} - \text{busy}`, unless the field always uses the letter (n, p) and the slide says what it is.

## Animation
- An algorithm is animated on one example before its code, proof or rules. An API gets a complete program that uses it, not only a list of calls.
- A slide about a process (a request, a lookup, a state change) follows one real example from an actual run: each step shows what it receives, what it works on and what it hands on, and the result moves to become the next input. Build it with `ProcessStage` and `usePhases`, fill its OUTLINE columns first, and have the ledger of facts written blind (`process-slide.md`). Else only fades; text changed in place types per character (`TypeText`). Measured results animate the data itself (`references/data-animation.md`).
- Never: 3D scenes, a camera that pans or zooms, a box on top of another box, more than one thing moving per click, more than 3.5 s of automatic play per click. A second click during play goes straight to the next step.
- For a new deck or process slide, show two directions as stills (start, mid-step, end) of the key slide; the user picks before you build.
- A component that follows the clicks reads `useClicks(key)` from `utils/clicks.js` (copied by `new_deck.py`), never `useSlideContext().$clicks`, and never names a variable `$clicks`. Every position is a function of the click count, so going back works. Every property a click changes is in a CSS transition, from `styles/motion.css` or the component's own style; a component that plays in timed phases sets `data-busy` on its root while it plays.
- Tool by OUTLINE change: appear, mark, value: clicks, `RevealTable` or `Dg`; a path that is the point: Motion Canvas (`motion-canvas`). Also: Magic Move, line highlight (one band), terminal typing (15 ms per character, a long command in 0.8 s; full-slide `.term.big` 40 px), code-to-diagram sync, before/after diff, annotated commands. No countdown timers.
- Step-by-step diagrams carry "Step x of y" and a caption, and end with the contrast case when there is one: what goes wrong without the key action, the changed element in the accent color. A quiz on that point comes right after it.
- Diagrams fill at least 70 % of the content width or height (1760 x 720 px), box text 24 px or more. With many rows, tighten the row pitch (down to 56 px, boxes 44 px) instead of scaling the picture down.
- Never animate the same content twice: after a line-by-line reveal, later slides show those lines at once. A complete file appears in full on one slide only, the earlier one; explanation from the later one goes to the script.

## Terminal, demos and quizzes
- The prompt is a plain `$`; inside a container or remote shell, that shell's own prompt (`/ # `). When the working directory matters, show it in the terminal title bar, updated after each `cd`; otherwise leave the bar empty.
- Trim output to the columns and lines that make the point, mark skipped lines with `...` and say in the note what was omitted and which moment a snapshot shows. No display-only flags such as `--format`. With grep, also match the header line (`grep -E 'Proto|9877'`).
- The final click state shows every command typed on the slide. Output matches the audience's environment, and examples that stand for different data look different.
- Commands run in order from the state earlier slides leave: create every file a slide reads with a command, cover what a repeat run causes (a name already in use), show how to leave interactive sessions (`exit`). Use small, fast downloads.
- Errors people really hit become 「常見錯誤」 slides: the real error first, then the fix. Two approaches are compared with the same command or metric and the same columns, ideally on the same subject.
- Quiz (A/B/C/D, show of hands, no Slido; its data in a small table between question and options): asked only after every concept, rule and term it depends on has been shown, options included (add a definition slide right before it when needed), and setting up content that comes later, never a joke. The question fits on one line (down to 46 px). The next click marks the correct option in the accent, mutes the others and fades in a short explanation.

## Flow
- Code or text that does not fit is shortened first; a smaller font is the last resort.
- Decks are reusable: no wording tied to one event or class (本課程, 學員, TA, 休息 10 分鐘, 今天 3 小時) on slides or in the script; use 接下來, 重點整理, 專案. Describe the audience's environment neutrally (「提供的 Linux 主機」), without the infrastructure behind it (virtualization platform, internal tools, hosts). Environment-specific steps and presenter-only details go in the script file, with the alternative.
- No abrupt jumps: add or reorder a bridging slide. Recap slides add something, such as a map of what was covered.
- Ask the user before restructuring a section.

## Checks before publishing
- Run the checker once more with `--theme`, then switch two swatches by hand and look at the diagrams.
- After every rebuild, restart the preview server and pass `--expect '<changed text>'`: a stale build then fails.
- Look at the screenshots (`--shots`) of changed slides at every click, then give them to a reader who has not seen the deck (`reading-test.md`).
- Check every SVG diagram at every click with a geometry script (reference: scripts/check-diagrams.py in seanyeh77/cluster-slurm-slides): a line running inside a box or across a label, overlapping labels, a label sticking out of its box, anything outside the viewBox. Then look at a full-resolution screenshot of the diagram alone.
- `check_zh.py` gives two false alarms on a Slidev file: the half-width colon in `::note::`, and missing spaces inside a later slide's frontmatter. Every other report counts.
- In Vue template attribute props, write `&amp;lt;` to show a literal `<`.
- Test interactive features in a real browser; arrow keys and space must still change slides afterwards.
- When asked for a review, run cheap reviewers in parallel, one role each: a learner without background, design system, accessibility, a presenter on a projector, interaction. Verify every finding; list the confirmed ones by severity, the rejected ones with the reason.

<!-- shared:deck-look -->
## Look shared by every deck

Palette, fonts and sizes (hybrid preset of the design system):
- Values: bg #fcfbfb, surface #ffffff, code and terminal-bar background (surface-sub) #f6f5f4, ink #171512, muted (ink-muted) #6d645a, rules (line) #e2dfdc, heavy rules and dividers #171512, accent 青 #027874 by default (chapter labels, section numbers, progress bar, list markers, note border, correct answers, takeaway lines, the one highlighted diagram element), accent-soft #e1efee by default (highlighted code lines, soft fills; a step that highlights every line, such as the `all` of `{all|2-3}`, gets no band: the code stays on its plain background in its syntax colors, and the theme's `.slidev-code:not(:has(.dishonored))` rule does this); accent-colored text reads `--accent-text` (the accent itself for every swatch, darkened only for a custom color below 4.5:1), inactive focus-index items in the muted ink #6d645a (lighter grays such as #aca49a fall below 4.5:1).
- Radius 0, up to 4 px on inline code (radius-sm and radius-md are 0 px in this preset); no shadows; frames keep 1.5 px borders in the line color, boxes and code frames 1.5 to 2 px.
- Fonts: titles Inter + Noto Sans TC, weight 700. Body Inter + Noto Sans TC. Code, terminal and mono labels Geist Mono + Noto Sans TC.
- One slide uses one Chinese family and at most three text sizes (for example label 24, body 34–36, conclusion 40–44, plus big numbers when the numbers are the point), even when more sizes would each be on the spec.
- Neutrals, fonts and the diagram fills (#aeacac, #e7e7e7, #adf0c7, #6eea9e) stay fixed in every theme and do not follow the accent.
- Sizes (px): title 54, body and lists 40, definitions 40, quiz options 35, cards 33, compare tables 34, step text 30, right-side note 30, code blocks 31, terminal 29, footer 18, chapter label 19.

Fixed elements on every slide:
- 7 px progress bar in the accent color at the top.
- Uppercase section label in the accent color top-left, with a gap below it.
- Footer rule: deck title on the left, page / total on the right.
- Optional small tag top-right naming the file or language (Dockerfile, Terminal).

Tables and decoration:
- Tables (compare and reference) look the same in every deck:
  - Header row: background neutral-100 #eeecea, ink text, weight 700, 30 px, one line. Never a colored or accent header cell, never a thick or dark rule under the header.
  - Body: ink text at the slide size (compare 34 px, reference 32 px), line height 1.45, cell padding 22 px 32 px, text top-aligned and left-aligned; numbers right-aligned with the unit in the column header.
  - First column: row labels in ink, weight 600, the same size as the body (never smaller or muted), column sized to its longest label so labels never wrap.
  - Lines: 1 px line color between all rows and columns; zebra rows in surface-sub #f6f5f4.
  - Code names (commands, options, errno, signals, file paths) in code style: mono, surface-sub background, 2 px smaller than the body, never broken across lines (`white-space: nowrap`; shorten the command or move the full form to the note).
  - A first column of values (numbers, settings), not row labels, stays at body weight.
  - Evidence tables (one row per item, 6 to 8 columns of measurements) may use 30 px for header and body with the full content width and no note column; explain the columns in one line under the table. More than 8 columns or 10 rows: split the table.
  - Frame: teaching theme 1.5 px line-color outer border, square corners, no shadow; UI variant no outer border, radius-lg and the card shadow.
- Avoid patterns that read as generic AI-generated design, in every theme: a lone sentence in a centered white card with a shadow; badges, chips or labels announcing a conclusion (「兩者相同」, 「正解」, 「重點」); check marks or icons on answers; gradients, glows and emoji as decoration; decorative icons next to headings. Emphasis comes from layout, size and the one accent color.
<!-- /shared:deck-look -->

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
