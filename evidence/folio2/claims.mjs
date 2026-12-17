// Run after the offline follow-up replay. Top coordinates are native PDF pixels.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { reference, forward, reverse } from '../../score_folio.mjs'
import { verifyMap, cite, locate } from '../../web/src/folio/citations.mjs'

const read = (file) => readFileSync(file, 'utf8')
const { cases, processor } = JSON.parse(read('runs/folio2/cases.json'))
const pins = JSON.parse(read('evidence/folio2/positions.json'))
const rows = read('evidence/folio2/references.psv')
  .split('\n')
  .map((s) => s.split('|'))
for (const [key, tops, approximate] of [
  ['US6037895', [352, 398], false],
  ['US7625077', [518, 560], false],
  ['US8086509', [944, 984], true],
  ['US10927914', [944, 984], true],
  ['US11290754', [1541, 1582], true],
  ['US10156944', [1154, 1196], true],
]) {
  test(
    key + ' reviewed claim lookup, PDF boxes and selection confidence',
    () => {
      const [, page, col, n, , ...phrases] = rows.find(
        (r) => r[0] === key && r[4] === 'claim',
      )
      const { text, mapping } = JSON.parse(
        read('runs/folio2/' + key + '/case.json'),
      )
      assert.equal(mapping.processor, processor)
      assert.equal(mapping.id, cases[key].edition)
      const [width, height] = key === 'US6037895' ? [2320, 3408] : [2560, 3300]
      verifyMap(
        text,
        mapping,
        Array.from({ length: cases[key].pages }, () => ({ width, height })),
      )
      const positions = pins[key + '/' + col + ':' + n]
      const expected = approximate ? 'approx_correct' : 'high_correct'
      const refs = phrases.map((phrase, i) => {
        const label = col + ':' + (+n + i)
        const ref = reference(
          text,
          label,
          phrase,
          positions[i],
          +page - Math.floor((+col - 1) / 2),
        )
        const line = mapping.lines.find(
          (l) => l.col === +col && l.line === +n + i,
        )
        assert.equal(line.page, +page)
        assert.equal(height - line.y - line.h, tops[i])
        assert.equal(forward(text, mapping, ref), expected)
        assert.equal(reverse(text, mapping, label, [ref]), expected)
        return ref
      })
      const query = col + ':' + n + '–' + (+n + 1)
      assert.equal(reverse(text, mapping, query, refs), expected)
      const span = locate(text, mapping, query)
      assert.equal(
        cite(text, mapping, span.start, span.end),
        (approximate ? '≈ ' : '') + span.bounds,
      )
    },
  )
}
