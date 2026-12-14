# Page transitions, accent picker and design tokens

## Headmatter
- Slidev, custom "Textbook" theme, light backgrounds only, canvas 1920 x 1080; keep the headmatter `scripts/new_deck.py` writes, and give an older deck the same (hash router, `transition: view-transition`, drawings off).

## Page transitions
- Page transitions are on by default; turn them off only when the user asks. Use the View Transitions API through `view-transitions.css` and `nav-dir.ts` from `templates/slidev/` (adapt the selectors to the deck's layout classes), never a CSS fade of the whole page, which shows two copies of every title at once.
- Present from Chrome: Firefox switches pages without animation. Check the transitions by sampling `document.documentElement.getAnimations({ subtree: true })` during a page change in a headless browser: the `::view-transition-*` animations must run, and the content animation must change with the direction.

## Accent picker
- Viewers choose the accent color in every deck, with the color dot at the right end of the Slidev nav bar. The default is 青 #027874 for the teaching theme and 藍 #2457d6 for the UI variant (`DEFAULT_ACCENT` in `accent.ts`, always one of its 8 swatches). When the deck has transitions, the popover also offers the page-transition choice, which the template does not have yet.
- Build the picker from `templates/slidev/`: `custom-nav-controls.vue` goes in the deck root, `accent.ts` in `utils/`, and `setup/main.ts` calls `applyAccent(storedAccent(), true)` once. `new_deck.py` does this only when the deck has no `setup/main.*`; otherwise add the three by hand. The popover is styled for the teaching theme; restyle it when the deck uses the UI variant.

## Tokens and fonts
- Decks use the "teaching" preset of seanyeh77/ui-design-system. Deck CSS reads the design-system token names (--bg, --surface, --surface-sub, --ink, --ink-muted, --line, --line-strong, --accent, --accent-soft, --radius-sm, --radius-md, --font-sans, --font-mono) and never hard-codes these values; the preset supplies them.
- Never let the browser fake a weight. A Chinese face that ships one weight (for example 芫荽 Iansui, used as body font in some older decks) turns every bold label, number and conclusion into synthesized bold that looks smeared next to a real bold title. Text that is bold, and every chart or component that mixes weights, uses a family that has the weight (Noto Sans TC 400/500/600/700). Check what actually renders, not the CSS: in a headless browser, `CSS.getPlatformFontsForNode` (Chrome DevTools Protocol) lists the face and glyph count used for each node.
- A deck that reuses older shared components or styles inherits whatever they hard-code (a teal written as `#0f766e`, an old `--tb-teal` variable, a fill inside an SVG). Before publishing, migrate every accent use in the components the deck renders to `--accent`, `--accent-soft` or `--accent-text` (a translucent accent through `color-mix(in srgb, var(--accent) 20%, transparent)`), and run the checker with `--theme` (see Checks before publishing in SKILL.md).
