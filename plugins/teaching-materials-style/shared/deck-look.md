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

## Titles and wording
- Titles never centered. Default top-left, content centered in the remaining space; on some slides the title sits right above the content. Section dividers centered horizontally: large section number in the accent color, subsections on the right.
- Titles concise and formal, never colloquial, never questions. Jokes and analogies go in the body, dialogue boxes or the script file.
- Every symbol and legend entry on a slide is explained on that same slide, in one short line (note column, caption, or beside the figure): ▲ ▼ =, arrows, colours, units, icons, code letters. A reader who lands on the slide must be able to read its symbols alone; the script, an earlier slide or the presenter's voice do not count. Terms and abbreviations are defined once, at first use (a note on the first slide that uses them, or a definition slide), not repeated on every slide, and not at all when the audience already knows them (their own product, or standard words of their field such as EMS or PUE for a data-centre audience). Prefer a self-explanatory name over a code letter or label: show "Suggest only" and "Original control", not "B" and "A" that the audience has to look up; if a letter is kept, the same slide says what it stands for. English labels in a diagram get a Chinese gloss where they first appear, in the figure's one-line caption (「Classify 分類、Candidates 候選、Probe runs 探測執行」), since the drawing stays English only. Check by listing every symbol, term and abbreviation with the line or slide that explains it, then remove definitions the audience does not need.
- All on-slide text (item titles, body, note column, takeaways, tables) uses formal written wording, not vivid colloquial phrases ("版本衝突", not "版本會打架").
