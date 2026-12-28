<script setup lang="ts">
// Contents of this deck, and search over every deck: / (setup/shortcuts.ts), the magnifier in the nav bar
// (custom-nav-controls.vue) or the page number (slide-top.vue) opens it. The index (virtual:slide-index from scripts/slide-index.mjs) loads on first use.
// A result in this deck changes the slide; a result in another deck opens ../<deck>/#/<page>, the layout of
// one folder per deck. In `slidev` dev mode only one deck is served, so only that deck is searched, unless
// VITE_SLIDES_SITE in .env.development names the published site (https://<user>.github.io/<repo>/).
// The magnifier is a focusable div, not a <button>: Slidev turns its shortcuts off while a button has focus.
import { computed, nextTick, ref, watch } from 'vue'
import { configs, useNav } from '@slidev/client'
import { currentDeck, marks, searchOpen, searchSlides } from '../utils/search.js'

type Entry = { deck: string, deckTitle: string, no: number, title: string, chapter: string, body: string, snippet: string }

const SITE = import.meta.env.VITE_SLIDES_SITE as string | undefined
const { go, total, currentPage } = useNav()
const dialog = ref<HTMLDialogElement>()
const input = ref<HTMLInputElement>()
const list = ref<HTMLElement>()
const query = ref('')
const active = ref(0)
const entries = ref<Entry[] | null>(null)
const failed = ref(false)
const deck = ref<string>()

// Nothing typed: the contents, every slide of this deck by chapter. A number: that slide first.
const toc = computed(() => !query.value.trim())
const found = computed(() => {
  if (!entries.value) return { results: [], total: 0 }
  const mine = entries.value.filter(here)
  if (toc.value) return { results: mine, total: mine.length }
  const hits = searchSlides(entries.value, query.value)
  const page = /^\d+$/.test(query.value.trim()) && mine.find(e => e.no === Number(query.value))
  if (!page) return hits
  const rest = hits.results.filter((e: Entry) => !(here(e) && e.no === page.no))
  const counted = searchSlides([page], query.value).total  // it may match and still be below the limit of the list
  return { results: [{ ...page, snippet: '' }, ...rest], total: hits.total + 1 - counted }
})
const results = computed(() => found.value.results as Entry[])
const here = (e: Entry) => e.deck === deck.value
const several = computed(() => new Set(entries.value?.map(e => e.deck)).size > 1)

const heading = (i: number) => toc.value && results.value[i].chapter && results.value[i].chapter !== results.value[i - 1]?.chapter
function atCurrent() {
  active.value = toc.value ? Math.max(0, results.value.findIndex(e => e.no === currentPage.value)) : 0
  nextTick(() => list.value?.querySelector('[aria-selected=true]')?.scrollIntoView({ block: 'nearest' }))
}
watch(query, atCurrent)
watch(searchOpen, (v) => { v ? open() : dialog.value?.open && dialog.value.close() })

async function open() {
  // Opened by the / keydown: wait until that key has been handled, so it is not typed into the field.
  await new Promise(r => setTimeout(r))
  if (!dialog.value || dialog.value.open) return
  query.value = ''
  dialog.value.showModal()
  input.value?.focus()
  if (!entries.value) {
    try {
      const all: Entry[] = (await import('virtual:slide-index')).default
      deck.value = currentDeck(all, { title: configs.title, total: total.value, pathname: location.pathname })
      entries.value = import.meta.env.DEV && !SITE && deck.value ? all.filter(here) : all
    }
    catch {
      failed.value = true
    }
  }
  atCurrent()
}

function onClose() {
  searchOpen.value = false
}

function url(e: Entry) {
  const page = `${e.deck}/#/${e.no}`
  if (import.meta.env.DEV && SITE) return new URL(page, SITE.endsWith('/') ? SITE : SITE + '/').href
  return new URL(`../${page}`, location.href.split('#')[0]).href
}

function choose(e: Entry | undefined) {
  if (!e) return
  dialog.value?.close()
  if (here(e)) go(e.no)
  else location.assign(url(e))
}

async function move(step: number) {
  const n = results.value.length
  if (!n) return
  active.value = (active.value + step + n) % n
  await nextTick()
  list.value?.querySelector('[aria-selected=true]')?.scrollIntoView({ block: 'nearest' })
}

// Keys in the dialog never reach Slidev's slide shortcuts. Esc is closed here: Slidev cancels the
// Esc keydown, which stops the dialog's own close request.
function onKey(ev: KeyboardEvent) {
  ev.stopPropagation()
  if (ev.isComposing) return
  if (ev.key === 'Escape') { ev.preventDefault(); dialog.value?.close() }
  else if (ev.key === 'ArrowDown') { ev.preventDefault(); move(1) }
  else if (ev.key === 'ArrowUp') { ev.preventDefault(); move(-1) }
  else if (ev.key === 'Enter') { ev.preventDefault(); choose(results.value[active.value]) }
}

// closedby="any" is missing in Safari: close on a press and release outside the panel.
let pressedOutside = false
const outside = (ev: PointerEvent) => {
  const r = dialog.value!.getBoundingClientRect()
  return ev.clientX < r.left || ev.clientX > r.right || ev.clientY < r.top || ev.clientY > r.bottom
}
function onDown(ev: PointerEvent) { pressedOutside = outside(ev) }
function onUp(ev: PointerEvent) {
  if (!('closedBy' in HTMLDialogElement.prototype) && pressedOutside && outside(ev)) dialog.value?.close()
}

function onIconKey(ev: KeyboardEvent) {
  if (ev.key === 'Enter' || ev.key === ' ') {
    ev.preventDefault()
    ev.stopPropagation()
    searchOpen.value = true
  }
}
</script>

<template>
  <div class="ss-wrap">
    <div
      class="ss-icon"
      role="button"
      tabindex="0"
      aria-haspopup="dialog"
      aria-label="目錄與搜尋"
      title="目錄與搜尋（/）"
      @click="searchOpen = true"
      @keydown="onIconKey"
    >
      <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6.5" /><path d="M15.5 15.5L21 21" /></svg>
    </div>
    <Teleport to="body">
      <dialog
        ref="dialog"
        class="ss-dialog"
        :class="{ 'is-toc': toc }"
        closedby="any"
        aria-label="目錄與搜尋"
        @close="onClose"
        @keydown="onKey"
        @pointerdown="onDown"
        @pointerup="onUp"
      >
        <div class="ss-field">
          <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6.5" /><path d="M15.5 15.5L21 21" /></svg>
          <input
            ref="input"
            v-model="query"
            type="text"
            role="combobox"
            aria-label="目錄與搜尋"
            aria-autocomplete="list"
            aria-controls="ss-list"
            :aria-expanded="results.length > 0"
            :aria-activedescendant="results.length ? `ss-opt-${active}` : undefined"
            placeholder="輸入頁碼或關鍵字，或點選下方的投影片"
            autocomplete="off"
            spellcheck="false"
          >
        </div>
        <ul id="ss-list" ref="list" class="ss-list" role="listbox" aria-label="投影片">
          <template v-for="(e, i) in results" :key="`${e.deck}-${e.no}`">
          <li v-if="heading(i)" class="ss-chap" role="presentation">{{ e.chapter }}</li>
          <li
            :id="`ss-opt-${i}`"
            role="option"
            class="ss-opt"
            :aria-selected="i === active"
            @click="choose(e)"
            @pointermove="active = i"
          >
            <span v-if="toc" class="ss-no">{{ e.no }}</span>
            <div class="ss-title">
              <template v-for="([t, m], k) in marks(e.title, query)" :key="k"><b v-if="m">{{ t }}</b><template v-else>{{ t }}</template></template>
            </div>
            <div v-if="!toc" class="ss-meta">{{ several ? e.deckTitle + ' · ' : '' }}{{ e.chapter ? e.chapter + ' · ' : '' }}第 {{ e.no }} 頁</div>
            <div v-if="!toc && e.snippet" class="ss-snip">
              <template v-for="([t, m], k) in marks(e.snippet, query)" :key="k"><b v-if="m">{{ t }}</b><template v-else>{{ t }}</template></template>
            </div>
          </li>
          </template>
        </ul>
        <div class="ss-foot" aria-live="polite">
          <span v-if="failed">無法載入索引</span>
          <span v-else-if="!entries">載入索引中</span>
          <span v-else-if="!query.trim()">共 {{ found.total }} 張</span>
          <span v-else-if="!found.total">沒有符合的投影片</span>
          <span v-else>{{ found.total }} 筆{{ found.total > results.length ? `，顯示前 ${results.length} 筆` : '' }}</span>
          <span class="ss-keys">↑ ↓ 選擇　Enter 前往　Esc 關閉</span>
        </div>
      </dialog>
    </Teleport>
  </div>
</template>

<style>
.ss-wrap { display: flex; align-items: center; padding: 0 2px; }
.ss-icon { width: 32px; height: 32px; display: grid; place-items: center; cursor: pointer; outline: none; color: var(--ink-muted); }
.ss-icon:hover { background: rgba(156, 163, 175, 0.15); color: var(--ink); }
.ss-icon:focus-visible { box-shadow: 0 0 0 2px var(--focus-ring); }
.ss-icon svg, .ss-field svg { width: 20px; height: 20px; fill: none; stroke: currentColor; stroke-width: 2; }
.ss-dialog {
  box-sizing: border-box; width: min(760px, calc(100vw - 32px)); max-height: min(640px, calc(100vh - 96px));
  margin: 10vh auto auto; padding: 0; border: 1.5px solid var(--line-strong); background: var(--surface); color: var(--ink);
  font: 16px/1.5 var(--font-sans); overscroll-behavior: contain;
}
.ss-dialog[open] { display: flex; flex-direction: column; }
.ss-dialog::backdrop { background: rgba(23, 21, 18, 0.4); overflow: hidden; overscroll-behavior: contain; }
.ss-field { display: flex; align-items: center; gap: 10px; padding: 0 16px; border-bottom: 1.5px solid var(--line); color: var(--ink-muted); }
.ss-field input { flex: 1; min-width: 0; height: 56px; border: 0; outline: none; background: transparent; font: 20px/1.4 var(--font-sans); color: var(--ink); }
.ss-field input::placeholder { color: var(--ink-muted); }
.ss-field:focus-within { border-bottom-color: var(--accent); }
.ss-list { list-style: none; margin: 0; padding: 0; overflow-y: auto; }
.ss-list:empty { display: none; }
.ss-opt { padding: 10px 16px 10px 13px; border-left: 3px solid transparent; border-bottom: 1px solid var(--line); cursor: pointer; }
.ss-opt[aria-selected=true] { border-left-color: var(--accent); background: var(--surface-sub); }
.ss-title { font-weight: 600; }
.ss-opt b { font-weight: 700; color: var(--accent-text); }
.ss-meta { font-size: 14px; color: var(--ink-muted); }
.ss-snip { font-size: 14px; color: var(--ink); margin-top: 2px; }
.ss-foot { display: flex; justify-content: space-between; gap: 16px; padding: 8px 16px; border-top: 1.5px solid var(--line); font-size: 13px; color: var(--ink-muted); }
.ss-list:empty + .ss-foot { border-top: 0; }
/* the contents: every slide at once, in columns */
.ss-dialog.is-toc { width: min(1240px, calc(100vw - 32px)); max-height: calc(100vh - 48px); margin-top: 24px; }
.is-toc .ss-list { columns: 4 270px; column-gap: 20px; padding: 8px 16px 14px; }
.ss-chap { break-after: avoid; padding: 8px 8px 2px; font-size: 14px; font-weight: 700; color: var(--accent-text); }
.is-toc .ss-opt { display: flex; gap: 8px; break-inside: avoid; padding: 4px 8px 4px 5px; border-bottom: 0; font-size: 15px; line-height: 1.4; }
.is-toc .ss-title { font-weight: 400; } .is-toc .ss-opt[aria-selected=true] .ss-title { font-weight: 600; }
.ss-no { flex: none; width: 1.5em; text-align: right; color: var(--ink-muted); font-variant-numeric: tabular-nums; }
@media print { .ss-wrap, .ss-dialog { display: none !important; } }
</style>
