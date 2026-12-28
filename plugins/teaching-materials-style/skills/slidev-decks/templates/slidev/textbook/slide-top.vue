<script setup>
import { computed } from 'vue'
import { useSlideContext } from '@slidev/client'
import { searchOpen } from './utils/search.js'

const { $page, $nav, $slidev, $frontmatter } = useSlideContext()
const pct = computed(() => ($page.value / $nav.value.total) * 100)
const onCover = computed(() => $frontmatter.value?.layout === 'cover')
</script>

<template>
  <div class="tb-progress" aria-hidden="true"><i :style="{ width: pct + '%' }" /></div>
  <div v-if="$frontmatter.ltag" class="ltag">{{ $frontmatter.ltag }}</div>
  <div class="tb-foot" :class="{ 'on-cover': onCover }">
    <span>{{ $slidev.configs.title }}</span>
    <span class="tb-page tb-toc" title="目錄與搜尋（/）" @click.stop="searchOpen = true">{{ $page }} / {{ $nav.total }}</span>
  </div>
</template>

<style>
/* the page number opens the contents; the padding makes it easy to hit */
.tb-toc { cursor: pointer; padding: 16px 0 16px 48px; margin: -16px 0; pointer-events: auto; }
.tb-toc:hover { color: var(--accent-text); text-decoration: underline; }
</style>
