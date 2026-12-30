---
name: teaching-materials-style
description: "SeanYeh's house style for documents, notes and diagrams: use for Markdown documents, technical docs, handouts, written reports and teaching notes (文件、筆記、講義), and for diagrams in any tool (架構圖、流程圖). Not for slides or animations: use slidev-decks, pptx-decks or motion-canvas."
---

# Documents, notes and diagrams

For slides or animations, load the matching skill instead of this one: `slidev-decks` for a slide deck (the default), `pptx-decks` for PowerPoint, `motion-canvas` for an animation in which something moves.

## Documents and notes

Write Markdown files unless another format is asked for, never Notion pages. Colours below apply only where the format has them (HTML, Word).

### Structure
- Table of contents at the top.
- H1 headings: English, bold, a divider below each.
- Start with an Overview section, end with a Reference section.
- H2 headings: green background. H3 headings: orange text.
- Near the top, a Background section of term definitions, grouped by theme, one H3 per term, with a line saying who can skip it. Define every term before the section that relies on it.

### Body text
- Never bold body text; only H1 headings are bold.
- Chinese prose, technical terms kept in English. Prefer the common English term ("burst") over an obscure Chinese coinage; define it at first use.
- Before each command, one sentence saying what it does, then the code block, then its Output.
- Long output goes in a toggle labelled "Example:" (`<details>` in Markdown).
- Config changes are shown as Before / After columns, in Markdown as a `diff` block.
- Every number carries its unit, in prose, code blocks and tables; in tables the unit goes in the column header (分, req/s, ms, 個, 筆).
- Write for a reader with no background in the topic.

### Callouts
- In Markdown `> [!NOTE]`, `> [!TIP]`, `> [!WARNING]`; an example is a quote starting with "Example:". Elsewhere line icons, never emoji. Label text is not bold.
- NOTE: blue background, report icon. TIP: green background, light-bulb icon. EXAMPLE: gray background, arrow icon. WARNING: yellow background, warning icon.
- Add a callout explaining any harder technical term (for example daemon).

### Links and scope
- Link related notes as further reading.
- Split a topic into a separate doc only when it is long enough to distract from the main focus, then link to it.
- The doc reads standalone: no references that only make sense from the conversation it came from ("this round", the date of the work session), and no citations the reader cannot see (section numbers of another report); state the content instead ("the earlier conclusion was…").

### Diagrams in docs
- For hard-to-understand or framework-type topics, first list the recommended diagrams and ask whether to include them. The user reviews each one; then place it at the matching spot with an image description.

### Reporting results
- Report results in full: individual sample values as well as the average, the control condition stated explicitly, and the side checks that were run (whether output changed, resource usage, startup time).

---

<!-- shared:every-output -->
## Rules for every output

Throughout, "audience" means whoever reads or watches: students, reviewers, teammates, judges.

- Load the `writing-style` skill before writing. For Chinese, do its last step too: zh-tw-writing at the commit named there, and its `check_zh.py` on the finished text.
- Every figure (accuracy, counts, sizes) has a recorded source: where it came from, when, and under what conditions (test set version, sample count, per-class or overall). Do not state a condition the source does not show (for example "all measured on unseen data"); ask instead.
- Fill tables of results from the data files with a script (print every number from the JSON or CSV, then copy), not by retyping from memory or from another report.
- When results on one slide or table come from different versions of a method, program or rule set, say which version each comes from on that slide (title or note), for example "P and S2 under rules /4, S1 under /5".
- Commands, output and measured numbers shown in a document or slide come from an actual run, never invented: run the commands when possible, keep example output faithful to current versions, and keep the same object's IDs, sizes and names consistent everywhere it appears.
- Numbers made up for an example carry no label (no 「示意」, 「數字為舉例」), and no figure is titled 「示意圖」. Never present them as measured.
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
