// Run after benchmark_folio.py. Keep post-review assertions separate from blind scores.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { cite, locate, verifyMap } from '../../web/src/folio/citations.mjs'

const read = (name) => JSON.parse(readFileSync('runs/folio1/' + name, 'utf8'))
const { cases, processor } = read('cases.json')
for (const [key, edition, page, expected] of [
  ['US9246398', 'US9246398B2', 42, 'there has generally been used an indirect-type AC power'],
  ['US10409358', 'US10409358B1', 9, 'Compact models are an important tool for use in the'],
]) {
  test(edition + ' reviewed 1:20 has the correct box and complete line in both directions', () => {
    const { text, mapping } = read(key + '/case.json')
    assert.equal(mapping.id, edition)
    assert.equal(mapping.processor, processor)
    verifyMap(text, mapping, Array.from({ length: cases[key].pages }, () => ({
      width: 2560, height: 3300,
    })))
    const line = mapping.lines.find((row) => row.col === 1 && row.line === 20)
    assert.equal(line.page, page)
    assert.equal(line.status, 'mapped')
    assert.deepEqual([3300 - line.y - line.h, 3300 - line.y], [1125, 1159])
    const start = text.indexOf(expected)
    assert.ok(start >= 0)
    assert.equal(start, text.lastIndexOf(expected))
    const end = start + expected.length
    assert.equal(cite(text, mapping, start, end), 'col. 1, l. 20')
    const result = locate(text, mapping, '1:20')
    assert.equal(result.approximate, false)
    assert.deepEqual([result.start, result.end], [start, end])
  })
}

for (const [key, edition, query, rows] of [
  ['US7149966', 'US7149966B2', '2:44–46', [
    [6, 2, 44, 'cessor that provides a freestyle-editing environment for'],
    [6, 2, 45, 'editing an XML document while monitoring the XML'],
    [6, 2, 46, 'document for well-formedness. The word processor moni'],
  ]],
  ['US9246398', 'US9246398B2', '2:67 through 3:1', [
    [42, 2, 67, 'able to set a cut-off frequency of the transfer characteristic of'],
    [43, 3, 1, 'the input voltage of the inverter section versus the DC voltage'],
  ]],
]) {
  test(edition + ' recovers complete reviewed rows and range ' + query, () => {
    const { text, mapping } = read(key + '/case.json')
    assert.equal(mapping.id, edition)
    assert.equal(mapping.processor, processor)
    verifyMap(text, mapping, Array.from({ length: cases[key].pages }, () => ({
      width: 2560, height: 3300,
    })))
    const span = locate(text, mapping, query)
    assert.equal(span.approximate, false)
    assert.equal(cite(text, mapping, span.start, span.end), span.bounds)
    const parts = rows.map(([page, col, line, expected]) => {
      const box = mapping.lines.find((r) => r.col === col && r.line === line)
      assert.equal(box.page, page)
      const part = locate(text, mapping, col + ':' + line)
      assert.equal(text.slice(part.start, part.end), expected)
      assert.equal(cite(text, mapping, part.start, part.end), 'col. ' + col + ', l. ' + line)
      return part
    })
    assert.equal(span.start, parts[0].start)
    assert.equal(span.end, parts.at(-1).end)
  })
}

for (const [key, edition, first, top] of [
  ['US6148757', 'US6148757A', 5, 352],
  ['US6685887', 'US6685887B1', 4, 351],
]) {
  test(edition + ' uses native older sheet geometry and resolves both reviewed ranges', () => {
    const { text, mapping } = read(key + '/case.json')
    assert.equal(mapping.id, edition)
    assert.equal(mapping.processor, processor)
    assert.deepEqual([mapping.width, mapping.height], [2320, 3408])
    assert.deepEqual(mapping.headers, [0, 1, 2].map(i => ({
      page: first + i, left: 2*i + 1, right: 2*i + 2,
    })))
    verifyMap(text, mapping, Array.from({ length: cases[key].pages }, () => ({
      width: 2320, height: 3408,
    })))
    const row = mapping.lines.find(l => l.col === 3 && l.line === 1)
    assert.equal(3408 - row.y - row.h, top)
    assert.equal(row.page, first + 1)
    const queries = ['1:20', '2:44', '2:45', '2:46', '2:67', '3:1']
    const phrases = readFileSync('evidence/folio1/references.psv', 'utf8')
      .split('\n').find(s => s.startsWith(key + '|')).split('|').slice(2)
    const spans = queries.map((query, i) => {
      const part = locate(text, mapping, query)
      assert.equal(part.approximate, false)
      assert.ok(text.slice(part.start, part.end).includes(phrases[i]))
      assert.equal(cite(text, mapping, part.start, part.end), part.bounds)
      return part
    })
    for (const [query, from, to] of [['2:44–46', 1, 3], ['2:67–3:1', 4, 5]]) {
      const range = locate(text, mapping, query)
      assert.deepEqual([range.start, range.end], [spans[from].start, spans[to].end])
      assert.equal(cite(text, mapping, range.start, range.end), range.bounds)
    }
  })
}
