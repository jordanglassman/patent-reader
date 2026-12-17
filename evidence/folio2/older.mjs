// Historical scan regressions after the offline follow-up benchmark.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { verifyMap, cite, locate } from '../../web/src/folio/citations.mjs'
import { reference, forward, reverse } from '../../score_folio.mjs'

const read = (name) => readFileSync(name, 'utf8')
const refs = read('evidence/folio2/references.psv').trim().split('\n').slice(1)
const pins = JSON.parse(read('evidence/folio2/positions.json'))
const { processor, cases } = JSON.parse(read('runs/folio2/cases.json'))
for (const [key, qualified] of [
  ['US4548249', ['6:6']],
  ['US5159751', ['3:20', '3:21']],
  ['US5679388', ['7:6']],
]) {
  test(key + ' pins the correct older scan rows in both directions', () => {
    const { text, mapping } = JSON.parse(
      read('runs/folio2/' + key + '/case.json'),
    )
    assert.equal(mapping.id, key + 'A')
    assert.equal(mapping.processor, processor)
    verifyMap(
      text,
      mapping,
      Array.from({ length: cases[key].pages }, () => ({
        width: 2320,
        height: 3408,
      })),
    )
    const rows = refs.filter((row) => row.startsWith(key + '|'))
    assert.equal(rows.length, 2)
    for (const row of rows) {
      const [, page, col, n, , ...phrases] = row.split('|')
      const positions = pins[key + '/' + col + ':' + n]
      const expected = phrases.map((phrase, i) => {
        const label = col + ':' + (+n + i)
        const ref = reference(
          text,
          label,
          phrase,
          positions[i],
          +page - Math.floor((+col - 1) / 2),
        )
        const status = qualified.includes(label)
          ? 'approx_correct'
          : 'high_correct'
        assert.equal(forward(text, mapping, ref), status)
        assert.equal(reverse(text, mapping, label, [ref]), status)
        return ref
      })
      const query = col + ':' + n + '–' + (+n + 1)
      const approx = qualified.includes(col + ':' + (+n + 1))
      assert.equal(
        reverse(text, mapping, query, expected),
        approx ? 'approx_correct' : 'high_correct',
      )
      const span = locate(text, mapping, query)
      assert.equal(
        cite(text, mapping, span.start, span.end),
        (approx ? '≈ ' : '') + span.bounds,
      )
    }
  })
}
