// Offline regression against the independently pinned third sample.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { cite, locate, verifyMap } from '../../web/src/folio/citations.mjs'

const read = (file) => JSON.parse(readFileSync('runs/folio3/' + file, 'utf8'))
const { cases, processor } = read('cases.json')
for (const [key, targets] of [
  ['US4873700', [
    [63, 50, 45, 2155, 2197, false, 'at different amplitude levels'],
    [64, 51, 5, 474, 522, true, 'second qualifier signal enabling'],
  ]],
  ['US5626108', [
    [26, 23, 24, 1346, 1388, true, 'the detection of a valve timing failure'],
    [28, 28, 14, 898, 940, true, 'revolutions per minute of said engine'],
  ]],
]) {
  test(key + ' uses the printed double-digit headings and native page positions', () => {
    const { text, mapping } = read(key + '/case.json')
    assert.equal(mapping.processor, processor)
    assert.equal(mapping.id, key + 'A')
    verifyMap(text, mapping, Array.from({ length: cases[key].pages },
      () => ({ width: 2320, height: 3408 })))
    for (const [page, col, n, top, next, approx, phrase] of targets) {
      const header = mapping.headers.find(h => h.page === page)
      assert.equal(header.left, col % 2 ? col : col - 1)
      assert.equal(header.right, header.left + 1)
      for (const [number, y] of [[n, top], [n + 1, next]]) {
        const line = mapping.lines.find(l => l.col === col && l.line === number)
        assert.equal(line.page, page)
        assert.ok(Math.abs(3408 - line.y - line.h - y) <= 3)
      }
      const span = locate(text, mapping, col + ':' + n + '-' + (n + 1))
      const selection = text.slice(span.start, span.end).replace(/\s+/g, ' ')
      assert.ok(selection.includes(phrase), selection)
      assert.equal(cite(text, mapping, span.start, span.end), (approx ? '≈ ' : '') + span.bounds)
    }
  })
}

test('The ambiguous claim boundary does not create a citation', () => {
  const { text, mapping } = read('US11166997/case.json')
  assert.ok(locate(text, mapping, '26:20').approximate)
  assert.throws(() => locate(text, mapping, '26:20-21'), /reliably/)
  assert.throws(() => locate(text, mapping, '26:21'), /reliably/)
})
