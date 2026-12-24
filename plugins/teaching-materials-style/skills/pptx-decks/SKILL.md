---
name: pptx-decks
description: "SeanYeh's house style for PowerPoint (.pptx) decks: use whenever he asks for a PowerPoint or .pptx file, or a briefing built from product screenshots (截圖做成簡報、PPT), and to change or check one. Use it together with the generic pptx skill: that one handles the file, this one the content, look, animation and checks."
---

# PowerPoint decks (pptx)

For decks delivered as .pptx, typically a briefing that walks through a product with real screenshots. The look (palette, fonts, sizes, no AI-style decoration) and the rules for symbols and terms follow the shared rules (Titles and wording; Look shared by every deck), translated to PowerPoint; the other rules cover what PowerPoint and screenshots add. Build with a generator script (for example pptxgenjs plus a post-processing step for animations), not by hand, so every fix is reproducible; steps by hand are for checking, or for a user who edits the deck themselves.

Run `python3 scripts/check_pptx.py deck.pptx` after every build; a deck is not finished while it exits with 1. It checks the XML (animations, Morph, zooms, contrast, decoration) and ends with what to check by hand.

Late in a long conversation only the first part of this file is still in view. When you cannot see its last section, Diagrams, read this file again before building or delivering.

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

## Content
- An external briefing explains how the system works, not only how to operate it: a data-flow diagram (where requests enter, which services they pass, where data is stored, how results return), the model deployment architecture (training source, inference engine, file format, whether a model change needs a redeploy, resource limits), and the external API (main endpoints, authentication and scopes, event notifications such as webhooks, plus a sequence diagram of one complete call). Check every architectural claim against the code or config, not memory.
- When adding a chapter, update the agenda, chapter numbers, summary slide and total page count with it.
- No speaker notes in the file unless the user wants them there; the talk script lives in a separate file.

## Layout
- Slides of the same kind use the same sizes: compute every position from shared layout constants (margins, content area, font sizes) instead of tuning slides one by one. Pictures scale to the content area keeping their aspect, centred. Check by viewing all slides as a contact sheet.
- No large empty areas: a picture or zoomed view fills the content area. When a zoom window's aspect differs from the display box, widen the window rather than leaving a void.
- Crops and zooms never cut through text, icons or lines: compute an ink map of the screenshot (small blocks, "ink" when the block's max−min brightness passes a threshold), then move each crop edge to the nearest run of blank blocks within a limit, ignoring border lines that span the whole image. Check all four edges of every crop zoomed in.
- Screenshot text must stay readable on the slide. Measure it, do not judge by eye: effective size in pt = the font size in the product (px at 1x) × displayed inches per source px × 72, with displayed inches per source px = picture width on the slide ÷ source px it shows. The smallest label inside a marked region must come out at 10 pt or more, marked numbers and headings at 12 pt or more. Fix in this order: (1) one screenshot per slide instead of two side by side; (2) crop to the region the marks point at; (3) recapture at a narrower window or panel (a 760 px drawer, a 1200 px window) so the same text is relatively larger, rather than upscaling a small crop or cutting a card or tab in half at the crop edge; (4) split into one slide per region with Morph. An overview slide may stay small only when every mark on it has its own zoom slide that passes the check. Print the effective sizes for every picture in the generator's checks, and fix anything under the limits before delivery.
- Screenshots are clean: no focus rings, carets, hover highlights or other capture-time state. Move focus and the pointer away before capturing; retouch the ones already taken and keep the original.
- Code, API paths and parameters use a monospace font that ships on every platform (Courier New). Preview once in a second renderer.

## Marks on screenshots
- A highlight frame fits what it points at: start from a rough box, then shrink it to the content's ink bounds with an even small margin. Use hand-set coordinates only where the automatic fit fails (busy backgrounds), and mark them as such.
- Frame accuracy is measured, not eyeballed: map each frame back to source pixels through the picture's crop and measure the margin to the nearest ink on all four sides. Margins on one frame agree within about 2 px; frames on one slide stay at least 4 px apart (two 2.25 pt lines closer than that merge into one thick bar); a frame edge never sits on a divider hairline (start just below it, or include it with a margin); pale bars and chips (grey on white) are missed by a grey-level threshold, so set those edges by hand and check at 200 dpi. A rough search box that stops inside the target (the "now" marker circle at its edge) makes the frame cut it: widen the search box, not the pad. Repeat the audit after every fix until it finds nothing; each fix can break a neighbour.
- Number badges never cover content or each other: place them in the gutter beside the picture; when another frame lies between, or the frame is far from the edge, put the badge at the frame's top-left corner; when two badges collide, move one to the top-right corner.
- Whatever the text says the system does must be visible on screen. Every point named in the caption has a mark, and a zoom slide when it is small. When the system shows it subtly (a thin dashed outline), say what it looks like.

## Redaction
- Blur or mask only what must be hidden (addresses, customer names), shaped to what is visible at capture time: when a popup covers part of the sensitive text, mask only the part left uncovered, never the popup.
- After changing a redaction, regenerate only the affected screenshots so hand retouches elsewhere are not overwritten, then zoom in on every slide that uses that screenshot.

## Checks before delivering
- After every build, run the checker, validate the XML against the schema (see the checks under Animation), render the file to PDF and images, and look at the changed slides at full resolution, not at a scaled-down contact sheet.
- Verify review findings against the source and renders before applying them; list rejected ones with the reason.

## Animation
Animation exists to pace the explanation: one click, one new idea. It is never decoration.

Triggers and steps
- Every step starts On Click. Elements that belong to the same idea (a box and the arrow that enters it, a message and its label) start With Previous on that same click. Never chain steps with After Previous so they play by themselves; the presenter controls the pace.
- Never skip: if the caption or the note names three steps, there are three clicks, in that order, and their numbers match the badges or the labels on screen.
- Entrance effects only. No exit, emphasis, flicker or colour-change effects; nothing that appeared disappears again.
- Going back (previous click or previous slide) must leave the slide in a correct state; check it.

Effects, timing and when to use each

| Situation | Effect | Timing |
|---|---|---|
| Building a diagram step by step: architecture, data flow, model deployment, a pipeline. Each step adds the next box with its incoming arrow, in the direction the data flows (left to right, top to bottom); the title and the outer frame or first box are there from the start | Entrance: Fade | 0.15 s, starts immediately on the click |
| A sequence diagram (request and response between two parties) | Entrance: Fade, one message arrow with its label per step; an optional message (for example a webhook) is the last step | 0.15 s |
| A set of results that should read as appearing one after another on a single click, for example coverage circles around each extinguisher | Entrance: Zoom (grow from the centre) plus fade, staggered | 0.3 s each; the first starts at once, each next one 0.2 s later (0, 0.2, 0.4 s ...) |
| Showing that something travels, when the movement explains something the drawn arrows did not | Fade in, then Motion Path along the drawn arrows | fade 0.15 s, path starts 0.15 s after the click and runs 0.85 s, so the whole step ends 1.0 s after the click; after every box and arrow it travels along is visible; only the conclusion may come later |
| Walking through a screenshot: overview, then a close-up of each numbered mark | Slide transition: Morph, between an overview slide and one zoom slide per mark | 0.5 s. Both slides hold the same picture with the same object name and only its crop changes, so the view glides and zooms; title, captions and chrome are identical so they stay still. Fallback for older PowerPoint: Fade transition |
| The agenda | Section Zoom tiles, one per chapter | 0.5 s; clicking a tile opens that chapter and returns to the agenda at its end |

- No click step runs longer than 1 s, delays included: fades 0.15 s, zooms 0.3 s, transitions 0.5 s, a motion path 0.85 s after its 0.15 s fade.
- One idea, one animation. Two animations (or an animation plus a Morph) never explain the same thing: an arrow that fades in and then a token that travels along it and shows nothing the arrow did not, a Morph that brings in a fallback route and then a token that walks the same route, a note line that restates what the animation just showed ("animation 1: ..."). Choose the one carrier of each idea (the fade, the glide or the movement), draw everything else without its own animation, and keep the note column to the ideas themselves. When a step would repeat an earlier one, remove the later step instead of adding a variation.
- Zoom slides: when any mark on a screenshot needs a close-up, every mark gets its own zoom slide, in badge order, so the walkthrough never jumps from mark 1 to mark 3.

Order of steps
- Context first, then the moving parts: on a diagram, the outer container and fixed parts (the frame, the legend, the two lifelines of a sequence diagram) are visible from the start; boxes then appear in the order the data or the work flows.
- Follow the reading and the causal order: source before destination, request before response, cause before effect, normal flow before the exception or optional path (an optional webhook, an error case) which comes last.
- A box and the arrow that leads into it appear together; an arrow never appears before both its ends are visible.
- Numbered marks on a screenshot follow the order of use in the product (the order a user would click), or top-left to bottom-right when there is no such order; the badges, the caption list and the zoom slides use that same order.
- Staggered items on one click (coverage circles) go in a fixed spatial order, for example left to right.

Never animated
- Title, chapter label, progress bar and footer.
- The takeaway line of a slide that is complete from the start. On a stepped slide it appears after the evidence it rests on.
- Screenshots themselves, and tables and text-only slides that steps would not make easier to understand: they are shown whole; the explanation goes in the caption or script.

Checks
- Play the slideshow from the first slide to the last and back: every click changes exactly one idea, in order, with no empty clicks and no skipped steps; Morph slides glide without a jump; zoom tiles return to the agenda.
- Export to PDF and confirm each animated slide shows its complete final state.
- Contrast is 4.5:1 or more for all text. The checker cannot tell for text over a picture: look at each of its warnings.
- List the animations of every slide next to the idea each one carries: an idea with two entries is a duplicate.
- LibreOffice opening the file proves little: it accepts XML that PowerPoint rejects and cannot play Morph or motion paths. Validate every slide XML against the ECMA-376 schema (pml-slide.xsd; the Apache POI `ooxml-schemas` jar carries the XSDs). Then open the deck in PowerPoint, play every animated slide, and save a copy from PowerPoint: diffing that copy against the generated file shows what PowerPoint rewrote or dropped. State plainly in the hand-off what was not played.

## Animation: traps when generating the XML
pptxgenjs cannot write animations; a post-processing step adds them. Read `references/animation-xml.md` before writing or changing that step, and also before adding Morph or agenda zooms by hand. Other viewers show no error when one of these is wrong:
- Never write a zoom from memory: copy the structure of a file PowerPoint or the user's template produced. The agenda uses one Section Zoom per chapter, never Summary Zoom.
- A fade-in and a motion path on one shape: `grpId="0"` and `grpId="1"`, each with its `<p:bldP>` when the shape has text. `<p:rCtr>` takes integers (`x="5550"`).
- Morph: one object keeps one `!!` name on every slide of a sequence (`!!screen`, `!!frame-1`).
- Takeaway text has animation off by default. Switch it on, as its own last step, only on a stepped slide whose conclusion rests on those steps.

<!-- shared:deck-look -->
## Look shared by every deck

Palette, fonts and sizes (hybrid preset of the design system):
- Values: bg #fcfbfb, surface #ffffff, code and terminal-bar background (surface-sub) #f6f5f4, ink #171512, muted (ink-muted) #6d645a, rules (line) #e2dfdc, heavy rules and dividers #171512, accent 青 #027874 by default (chapter labels, section numbers, progress bar, list markers, note border, correct answers, takeaway lines, the one highlighted diagram element), accent-soft #e1efee by default (highlighted code lines, soft fills); accent-colored text reads `--accent-text` (the accent itself for every swatch, darkened only for a custom color below 4.5:1), inactive focus-index items in the muted ink #6d645a (lighter grays such as #aca49a fall below 4.5:1).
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
