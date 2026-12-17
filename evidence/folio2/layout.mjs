// Reviewed full rows from the two remaining follow-up grants.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { verifyMap, cite, locate } from '../../web/src/folio/citations.mjs'

const read = (name) => JSON.parse(readFileSync('runs/folio2/' + name, 'utf8'))
const { processor, cases } = read('cases.json')
const compact = (s) => s.replace(/\s/g, '')
for (const [key, range, rows] of [
  ['US7019912', '10:10–11', [
    ['10:10', 13, 718, 'group, a positive second lens group, and a positive third lens'],
    ['10:11', 13, 761, 'group, in this order from an object,'],
    ['2:28', 9, 1483, '0.8<f2/(fw*ft)1/2<1.3(2)', 'equation'],
    ['6:60', 11, 2798, '5 −2.095 0.70 1.58547 29.9', 'table'],
  ]],
  ['US9359325', '41:20–21', [
    ['41:20', 24, 1142, 'Acute Kidney Injury.” J Am Soc Nephrol, 2009, vol. 20,'],
    ['41:21', 24, 1183, '1754-1764, the teachings of which are incorporated herein by'],
    ['42:30', 24, 1554, 'Lip-Tau 39.5% 50%', 'table'],
  ]],
]) {
  test(key + ' preserves printed positions, full rows and qualifications', () => {
    const { text, mapping } = read(key + '/case.json')
    assert.equal(mapping.processor, processor)
    verifyMap(text, mapping, Array.from({ length: cases[key].pages },
      () => ({ width: 2560, height: 3300 })))
    for (const [query, page, top, expected, reason] of rows) {
      const line = mapping.lines.find(l => l.col + ':' + l.line === query)
      assert.equal(line.page, page)
      assert.equal(3300 - line.y - line.h, top)
      assert.equal(line.reason, reason)
      const span = locate(text, mapping, query)
      assert.equal(compact(text.slice(span.start, span.end)), compact(expected))
      assert.equal(cite(text, mapping, span.start, span.end), (reason ? '≈ ' : '') + span.bounds)
    }
    const span = locate(text, mapping, range)
    assert.equal(compact(text.slice(span.start, span.end)), compact(rows[0][3] + rows[1][3]))
    assert.equal(cite(text, mapping, span.start, span.end), span.bounds)
  })
}
