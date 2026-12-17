import assert from 'node:assert/strict'
import test from 'node:test'
import { classify, reference, forward, reverse } from '../../score_folio.mjs'

test('synthetic repeated phrases are pinned independently, including UTF-16 offsets', () => {
  const text = 'X😀 a b  a b'
  const r = reference(text, '3:1', 'ab', 5, 8)
  assert.equal(r.page, 9)
  assert.equal(text.slice(r.start, r.end), 'a b')
  assert.equal(r.start, text.lastIndexOf('a'))
  assert.throws(() => reference(text, '3:1', 'ax', 5, 8), /changed/)
  assert.equal(reference(text, '3:1', '!ambiguous', null, 8), null)
})
test('synthetic self-consistent shifted map fails in both directions', () => {
  const text = 'abc def'
  const r = { page: 1, col: 1, line: 1, start: 0, end: 3 }
  const map = {
    lines: [
      { page: 1, col: 1, line: 1, status: 'unresolved' },
      { page: 1, col: 1, line: 2, status: 'mapped' },
    ],
    ranges: [{ ...r, line: 2 }],
  }
  assert.equal(forward(text, map, r), 'high_off_one')
  assert.equal(reverse(text, map, '1:2', [{ ...r, line: 2, start: 4, end: 7 }]), 'high_wrong_passage')
  assert.equal(reverse(text, map, '1:1', [r]), 'unavailable')
  map.lines[1].status = 'approximate'
  assert.equal(forward(text, map, r), 'approx_off_one')
  assert.equal(classify({ ...r, page: 2 }, r), 'wrong_page')
  assert.equal(classify({ ...r, col: 2 }, r), 'wrong_column')
  assert.equal(classify({ ...r, line: 4 }, r), 'off_multiple')
})
