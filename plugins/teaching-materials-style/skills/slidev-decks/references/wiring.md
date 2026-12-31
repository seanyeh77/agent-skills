# Page transitions, accent picker, search and design tokens

## Before changing an older deck
- Look for a pinned checker (a commit in the project's own check script or CI). Run the present `check_slides.py` on the unchanged deck first, and show the user what it finds that the pinned one does not: one deck was reviewed six times with a checker that could not see its overlapping text.

## Headmatter
- Slidev, custom "Textbook" theme, light backgrounds only, canvas 1920 x 1080; keep the headmatter `scripts/new_deck.py` writes, and give an older deck the same (hash router, `transition: view-transition`, drawings off).

## Page transitions
- Page transitions are on by default; turn them off only when the user asks. Use the View Transitions API through `view-transitions.css` and `nav-dir.ts` from `templates/slidev/` (adapt the selectors to the deck's layout classes), never a CSS fade of the whole page, which shows two copies of every title at once.
- Present from Chrome: Firefox switches pages without animation. Check the transitions by sampling `document.documentElement.getAnimations({ subtree: true })` during a page change in a headless browser: the `::view-transition-*` animations must run, and the content animation must change with the direction.

## Clicks inside a slide
- `templates/slidev/` holds `utils/clicks.js`, `utils/phases.js`, `styles/motion.css`, `utils/copy.js` (the one copy button, `command-page.md`), the components `Stepper`, `Dg`, `RevealTable`, `Gantt`, `TerminalTyping`, `Note`, `Camera` and `ProcessStage`, and the layouts `compare` and `focus`. `new_deck.py` copies the ones a deck lacks and names the ones that differ. They depend on each other, so update them together.
- `styles/motion.css` holds the transitions and the rule that hides every stacked text but the current one. `styles/index.css` imports it on its first line; its selectors start with `.slidev-layout`, so it still wins over the theme below it.
- The Textbook look is in `templates/slidev/textbook/`: `styles/theme.css`, the other layouts (`cover`, `textbook`, `figure`, `section`, `quiz` and more), `slide-top.vue` (progress bar and footer), `Tile` for `bento`, `utils/split.js` and two setup files. `new_deck.py` copies it only into a directory with no `styles/index.*`; into an older deck copy what it names by hand. The components need the theme's rules for `.sd`, `.term`, `.cmp`, `.fc` and `.rt`. `theme.css` is mostly built CSS on two long lines: do not edit those, add rules at its end or in the deck's `styles/index.css`.
- An older component that reads `useSlideContext().$clicks` jumps on the first click after a page change: replace it with `useClicks(key)`, the key unique to what the component shows.
- A step that highlights every line of a code block, such as the `all` of `{all|2-3}`, gets no band: the code stays on its plain background in its syntax colors. The theme rule `.slidev-code:not(:has(.dishonored))` does this; keep it when you change the highlight styles.
- Every line of a stepped code block has the same box (the last rule of `theme.css`); only colours differ between marked and unmarked lines. An older deck whose marks jump lacks that rule: copy it to the end of its `styles/index.css`.

## Walking through a screenshot
- `Camera` shows a real screenshot through a window: the whole picture first, then every click moves and zooms to one part and frames it. A step with `drag` lets the presenter drag a control of the product (a time slider, a splitter): it needs one real picture per place of the control, taken by a script, about 90 KB each at 1600 px width; the grip moves there and back once as a demonstration. The props are described at the top of the file.
- Take the screenshots with a script (Playwright, `deviceScaleFactor: 2`, one viewport size for all) with made-up data, no customer names or addresses, so they can be taken again after the product changes. Save as webp: a tenth of the size of a PNG.
- One panel per click. Four panels in one frame with one sentence did not explain any of them. The note answers: what is this number, what is normal, and what does it mean when it turns red. Take the meaning from the product's own code or configuration, not from its label.
- Read the coordinates from the page (`getBoundingClientRect()` in the capture script) and put the frame in the empty space around the panel: not through a title, a button or an axis. The checker warns (`frame`) when a side runs through something; look at every step anyway.
- Several states of one page (normal, no data, connection lost) are several pictures of the same size: the window stays, the picture fades.

## Components for common figures
- `SyncCode`: the state of an algorithm (variables, two to five areas, processes that move between them) beside its program; the line highlight of the code block takes the same clicks. Every list has one entry per step, the opening included. The slot `stage` replaces the left side by another drawing, 740 px wide.
- Three components have a time axis. `Timeline`: jobs that repeat (schedules, polls, backups), a mark for every run. `DgLanes`: several rows of work that lasts from a start to an end (threads on a core, requests). `Gantt`: one such row, with waiting times and decision points.
- `JsonDoc`: a JSON message, record or settings file that a script wrote, in Slidev's own code block, so title, colours and copy button are those of a ```json fence. The lines of one part are marked per click and the others turn gray; with nothing marked, all are in colour; the note says what the field means, its unit, who sends it and where it is shown. Text in a format (JSON, YAML, code, terminal) is never shown in one colour.
- `Bars`: horizontal bars that grow from zero, a group of rows per click, to compare sizes or show the state of several parts; it often says more than a table. Two values per row (before and after) or gains against a baseline: `data-animation.md`.
- The props are described at the top of each file.

## Accent picker
- Viewers choose the accent color in every deck, with the color dot at the right end of the Slidev nav bar. The default is 青 #027874 for the teaching theme and 藍 #2457d6 for the UI variant (`DEFAULT_ACCENT` in `accent.ts`, always one of its 8 swatches). When the deck has transitions, the popover also offers the page-transition choice, which the template does not have yet.
- Build the picker from `templates/slidev/`: `custom-nav-controls.vue` goes in the deck root with `components/DeckDownloads.vue` and `components/SlideSearch.vue`, `accent.ts` in `utils/`, and `setup/main.ts` calls `applyAccent(storedAccent(), true)` once. `new_deck.py` does this only when the deck has no `setup/main.*`; otherwise add the three by hand. The popover is styled for the teaching theme; restyle it when the deck uses the UI variant.

## Slide search
- Every new deck has it: `/` or the magnifier in the nav bar opens the contents: every slide of the deck by chapter, the current one marked. Typing a page number puts that slide first; other text finds slides by title, chapter and text in every deck of the directory. Enter or a click goes there. The page number in the footer of the Textbook look (`slide-top.vue`) opens it too. Leave it out only when the user asks.
- Files from `templates/slidev/`: `components/SlideSearch.vue`, `utils/search.js`, `scripts/slide-index.mjs`, `vite.config.ts` (the plugin `slideIndex()`), `setup/shortcuts.ts` and the `<SlideSearch />` line in `custom-nav-controls.vue`. `new_deck.py` never changes an existing one of the last three and names what to add; add the Vite plugin first, because the build fails when the dialog is used without it.
- The index is made from the source files at every build; nothing is kept by hand. `node scripts/slide-index.mjs` prints the slides without a title, which can only be found by their text.
- `/` also works while a Chinese input method is on: the browser then reports ㄥ or `Process` instead of `/`, so `setup/shortcuts.ts` listens for the key itself. An older deck copies that file again, and `components/SlideSearch.vue` and `slide-top.vue` for the contents (it needs `utils/search.js` to build, and `<SlideSearch />` in the nav bar to open anything; a deck with its own footer adds only the click on its page number).
- It reads the decks with `@slidev/parser`, which npm installs with `@slidev/cli`; with pnpm add it to `devDependencies`.
- Several decks: see `publish.md`.

## Tokens and fonts
- Decks use the "teaching" preset of seanyeh77/ui-design-system. Deck CSS reads the design-system token names (--bg, --surface, --surface-sub, --ink, --ink-muted, --line, --line-strong, --accent, --accent-soft, --radius-sm, --radius-md, --font-sans, --font-mono) and never hard-codes these values; the preset supplies them.
- Never let the browser fake a weight. A Chinese face that ships one weight (for example 芫荽 Iansui, used as body font in some older decks) turns every bold label, number and conclusion into synthesized bold that looks smeared next to a real bold title. Text that is bold, and every chart or component that mixes weights, uses a family that has the weight (Noto Sans TC 400/500/600/700). Check what actually renders, not the CSS: in a headless browser, `CSS.getPlatformFontsForNode` (Chrome DevTools Protocol) lists the face and glyph count used for each node.
- A deck that reuses older shared components or styles inherits whatever they hard-code (a teal written as `#0f766e`, an old `--tb-teal` variable, a fill inside an SVG). Before publishing, migrate every accent use in the components the deck renders to `--accent`, `--accent-soft` or `--accent-text` (a translucent accent through `color-mix(in srgb, var(--accent) 20%, transparent)`), and run the checker with `--theme` (and `--old-accent '#0f766e'` for a color they may hard-code; see Checks before publishing in SKILL.md).
