// node --test scripts/search.test.mjs: the slide index of the decks in this folder and the search over it.
import assert from 'node:assert/strict'
import { dirname, join } from 'node:path'
import { test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { marks, searchSlides } from '../utils/search.js'
import { buildIndex, plainText } from './slide-index.mjs'

const root = join(dirname(fileURLToPath(import.meta.url)), '..')
const { entries } = await buildIndex(root)

test('every slide is indexed with a title (definition and quiz slides by term and question)', () => {
  assert.ok(entries.length > 0)
  assert.deepEqual(entries.filter(e => !e.title).map(e => `${e.deck} ${e.no}`), [])
})

test('each slide is found by its own title, on its own page', () => {
  for (const e of entries) {
    const { results } = searchSlides(entries, e.title, Infinity)
    assert.ok(results.some(r => r.deck === e.deck && r.no === e.no), `${e.deck} ${e.no}: ${e.title}`)
  }
})

test('title matches rank above text matches, and every word must match', () => {
  const list = [
    { deck: 'd', deckTitle: 'D', no: 1, title: 'Intro', chapter: '', body: 'uses a TLB' },
    { deck: 'd', deckTitle: 'D', no: 2, title: 'TLB', chapter: '', body: '' },
  ]
  assert.deepEqual(searchSlides(list, 'tlb').results.map(r => r.no), [2, 1])
  assert.equal(searchSlides(list, 'tlb zzzq').total, 0)
  assert.match(searchSlides(list, 'tlb').results[1].snippet, /TLB/)
})

test('plainText drops markup and keeps words in attribute values', () => {
  assert.equal(plainText('<Gantt :captions="[\'CPU 計算\']" /> **粗體** $\\text{waiting}$'), 'CPU 計算 粗體 waiting')
})

test('marks splits out the query words', () => {
  assert.deepEqual(marks('Page Fault 處理', 'fault'), [['Page ', false], ['Fault', true], [' 處理', false]])
})
