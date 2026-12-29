<script setup lang="ts">
// Download menu in the Slidev nav bar: the files that scripts/downloads.mjs puts beside a published deck.
// Only a build with VITE_DOWNLOADS=1 has it (.github/workflows/pages.yml), so there is no dead button anywhere else.
import { nextTick, onBeforeUnmount, ref } from 'vue'

const on = !!import.meta.env.VITE_DOWNLOADS
const folder = `${import.meta.env.BASE_URL}downloads/`
const files = ref<{ file: string, label: string, size: number }[]>()
const failed = ref(false)
const open = ref(false)
const dot = ref<HTMLElement>()
const pop = ref<HTMLElement>()
const pos = ref({ left: 0, bottom: 0, width: 400 })
const mb = (n: number) => n < 1e5 ? `${Math.ceil(n / 1e3)} KB` : `${(n / 1e6).toFixed(1)} MB`

function place() {
  const r = dot.value!.getBoundingClientRect(), width = Math.min(400, window.innerWidth - 16)
  pos.value = { left: Math.max(8, Math.min(r.left, window.innerWidth - width - 8)), bottom: window.innerHeight - r.top + 8, width }
}

async function show() {
  place()
  open.value = true
  document.addEventListener('pointerdown', outside, true)
  window.addEventListener('resize', place)
  if (!files.value) {
    failed.value = false
    try {
      const r = await fetch(`${folder}index.json`)
      if (!r.ok) throw new Error(String(r.status))
      files.value = await r.json()
    } catch { failed.value = true }
  }
  await nextTick()
  ;(pop.value?.querySelector<HTMLElement>('a') ?? pop.value)?.focus()
}

function close(refocus: boolean) {
  open.value = false
  document.removeEventListener('pointerdown', outside, true)
  window.removeEventListener('resize', place)
  if (refocus) dot.value?.focus()
}

function outside(e: Event) {
  if (!pop.value?.contains(e.target as Node) && !dot.value?.contains(e.target as Node)) close(false)
}

function toggle() { open.value ? close(true) : show() }

function onDotKey(e: KeyboardEvent) {
  if (e.key !== 'Enter' && e.key !== ' ') return
  e.preventDefault()
  e.stopPropagation()
  toggle()
}

// Keys inside the menu never reach Slidev's slide shortcuts.
function onPopKey(e: KeyboardEvent) {
  e.stopPropagation()
  if (e.key === 'Escape') { e.preventDefault(); close(true); return }
  const step = { ArrowDown: 1, ArrowUp: -1 }[e.key]
  if (!step) return
  e.preventDefault()
  const all = [...pop.value!.querySelectorAll('a')]
  all[(all.indexOf(document.activeElement as HTMLAnchorElement) + step + all.length) % all.length]?.focus()
}

onBeforeUnmount(() => close(false))
</script>

<template>
  <div v-if="on" class="dd-wrap">
    <div
      ref="dot" class="dd-icon" role="button" tabindex="0" aria-haspopup="dialog" :aria-expanded="open"
      aria-label="下載" title="下載" @click="toggle" @keydown="onDotKey"
    >
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 4v11M7 10.5l5 5 5-5M5 20h14" /></svg>
    </div>
    <Teleport to="body">
      <div
        v-if="open" ref="pop" class="dd-pop" role="dialog" aria-label="下載這份簡報" tabindex="-1"
        :style="{ left: pos.left + 'px', bottom: pos.bottom + 'px', width: pos.width + 'px' }" @keydown="onPopKey"
      >
        <div class="dd-title">下載這份簡報</div>
        <a v-for="f in files" :key="f.file" :href="folder + encodeURIComponent(f.file)" :download="f.file">
          <span>{{ f.label }}</span><span class="dd-size">{{ mb(f.size) }}</span>
        </a>
        <div v-if="failed" role="alert">讀不到下載清單，請檢查網路後再試一次。</div>
        <div v-else-if="!files">正在讀取清單…</div>
        <div v-else-if="!files.length">目前沒有可以下載的檔案。</div>
      </div>
    </Teleport>
  </div>
</template>

<style>
.dd-wrap { display: flex; align-items: center; padding: 0 2px; }
.dd-icon { width: 32px; height: 32px; display: grid; place-items: center; cursor: pointer; outline: none; color: var(--ink-muted); }
.dd-icon:hover { background: rgba(156, 163, 175, 0.15); color: var(--ink); }
.dd-icon:focus-visible { box-shadow: 0 0 0 2px var(--focus-ring); }
.dd-icon svg { width: 20px; height: 20px; fill: none; stroke: currentColor; stroke-width: 2; }
.dd-pop {
  position: fixed; z-index: 200; box-sizing: border-box; padding: 16px 8px 8px; outline: none;
  background: var(--surface); color: var(--ink); border: 1.5px solid var(--line); font: 14px/1.5 var(--font-sans);
}
.dd-title { font-weight: 700; margin-bottom: 6px; }
.dd-pop > div { padding: 0 8px; }
.dd-pop a { display: flex; justify-content: space-between; gap: 16px; padding: 7px 8px; color: inherit; text-decoration: none; border: 0; outline: none; }
.dd-pop a:hover { background: rgba(156, 163, 175, 0.15); }
.dd-pop a:focus-visible { box-shadow: inset 0 0 0 2px var(--focus-ring); }
.dd-size { color: var(--ink-muted); white-space: nowrap; font-variant-numeric: tabular-nums; }
</style>
